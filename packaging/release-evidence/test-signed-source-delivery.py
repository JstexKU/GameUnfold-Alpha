"""Test signed source-delivery binding with disposable keys and synthetic bytes."""
import copy
import hashlib
import json
import runpy
import subprocess
import tempfile
from pathlib import Path

verify = runpy.run_path(str(Path(__file__).with_name("verify-signed-source-delivery.py")))["verify"]
REV = "a" * 40


def main():
    with tempfile.TemporaryDirectory(prefix="gu-signed-source-") as directory:
        work = Path(directory)
        home, root = work / "gnupg", work / "staging"
        home.mkdir(mode=0o700)
        root.mkdir()

        def gpg(*args):
            return subprocess.check_output(
                ["gpg", "--homedir", str(home), "--batch", "--no-tty", *args], timeout=60)

        def entry(name, kind):
            raw = (root / name).read_bytes()
            return {"name": name, "kind": kind, "size": len(raw),
                    "sha256": hashlib.sha256(raw).hexdigest()}

        try:
            gpg("--pinentry-mode", "loopback", "--passphrase", "",
                "--quick-generate-key", "GameUnfold source fixture", "ed25519", "sign", "1d")
            fp = next(s.split(":")[9] for s in gpg("--with-colons", "--list-secret-keys")
                      .decode().splitlines() if s.startswith("fpr:"))
            ring = work / "public.gpg"
            ring.write_bytes(gpg("--export", fp))
            for kind in ("binary", "source", "notice", "build_recipe", "review"):
                (root / (kind + ".fixture")).write_text("synthetic " + kind)
            files = [entry(kind + ".fixture", kind)
                     for kind in ("binary", "source", "notice", "build_recipe", "review")]
            own = {"id": "gameunfold", "version": "0.0.30", "scope": "bundled",
                   "source_identity": REV}
            peer = {"id": "external-fixture", "version": "1", "scope": "external",
                    "source_identity": "fixture-only"}
            inventory = {"schema": 1, "revision": REV, "format": "deb",
                         "binary_sha256": files[0]["sha256"], "components": [own, peer]}

            def prepare(inv, components):
                (root / "component-inventory.json").write_text(json.dumps(inv))
                inv_entry = entry("component-inventory.json", "review")
                source = {"schema": 1, "revision": REV, "format": "deb",
                          "binary": "binary.fixture", "components": components,
                          "files": [*files, inv_entry]}
                (root / "source-delivery.json").write_text(json.dumps(source))
                manifest = {"schema": 1, "project": "GameUnfold", "version": "0.0.30",
                            "source_revision": REV, "channel": "ci-test",
                            "files": [{k: v for k, v in f.items() if k != "kind"}
                                      for f in [*source["files"], entry("source-delivery.json", "review")]]}
                (root / "release-manifest.json").write_text(json.dumps(manifest))
                (root / "release-manifest.json.sig").unlink(missing_ok=True)
                gpg("--local-user", fp, "--digest-algo", "SHA256", "--output",
                    str(root / "release-manifest.json.sig"), "--detach-sign",
                    str(root / "release-manifest.json"))
                return inv_entry["sha256"]

            components = [
                {**own, "license": "GPL-3.0-only", "review_status": "REVIEWED_FOR_STAGING",
                 "materials": [f["name"] for f in files[1:]] + ["component-inventory.json"]},
                {**peer, "license": "fixture-only", "review_status": "REVIEWED_FOR_STAGING",
                 "materials": ["review.fixture"]},
            ]

            def check(digest, expected=None):
                try:
                    result = verify(root, ring, fp, REV, "0.0.30", "ci-test", digest)
                except (ValueError, OSError) as error:
                    assert expected and expected in str(error), error
                    print("PASS: rejected", expected)
                else:
                    assert expected is None and result == 2
                    print("PASS: signed synthetic source delivery")

            pin = prepare(inventory, components)
            check(pin)
            check("0" * 64, "Independent inventory digest mismatch")
            check(prepare(inventory, components[:1]), "Component inventory mismatch")
            changed = copy.deepcopy(components)
            changed[1]["version"] = "2"
            check(prepare(inventory, changed), "Component inventory mismatch")
            altered = {**inventory, "binary_sha256": "0" * 64}
            check(prepare(altered, components), "Inventory artifact identity mismatch")
            pin = prepare(inventory, components)
            (root / "source-delivery.json").write_text("{}")
            check(pin, "Size mismatch")
            print("PASS: signed binding positive and five negative scenarios")
        finally:
            subprocess.run(["gpgconf", "--homedir", str(home), "--kill", "all"],
                           check=False, timeout=10)


if __name__ == "__main__":
    main()
