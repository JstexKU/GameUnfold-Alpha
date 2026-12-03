"""Exercise the manifest verifier with temporary, explicitly non-production keys."""
import copy
import hashlib
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

VERIFY = Path(__file__).with_name("verify-release-manifest.py")
REVISION = sys.argv[1]
VERSION = "0.0.30"
MANIFEST = "release-manifest.json"
SIG = MANIFEST + ".sig"


def gpg(home, *args):
    return subprocess.check_output(
        ["gpg", "--homedir", str(home), "--batch", "--no-tty", *args],
        timeout=60,
    )


def generate(home, label):
    home.mkdir(mode=0o700)
    gpg(home, "--pinentry-mode", "loopback", "--passphrase", "",
        "--quick-generate-key", f"GameUnfold disposable CI {label}", "ed25519", "sign", "1d")
    listing = gpg(home, "--with-colons", "--list-secret-keys").decode()
    return next(line.split(":")[9] for line in listing.splitlines() if line.startswith("fpr:"))


def sign(home, fingerprint, root):
    (root / SIG).unlink(missing_ok=True)
    gpg(home, "--local-user", fingerprint, "--digest-algo", "SHA256",
        "--output", str(root / SIG), "--detach-sign", str(root / MANIFEST))


def check(root, keyring, fingerprint, label, good=False, revision=REVISION,
          channel="ci-test", expected=""):
    result = subprocess.run(
        [sys.executable, str(VERIFY), str(root), "--keyring", str(keyring),
         "--fingerprint", fingerprint, "--revision", revision, "--version", VERSION,
         "--channel", channel], check=False, capture_output=True, text=True, timeout=30,
    )
    if good:
        assert result.returncode == 0 and "PASS:" in result.stdout, result
    else:
        assert result.returncode == 1 and result.stderr.startswith("REJECTED:"), result
        assert expected in result.stderr, result
    print(f"PASS: {label}", flush=True)


def main():
    with tempfile.TemporaryDirectory(prefix="gu-signing-fixture-") as directory:
        work = Path(directory)
        trusted, foreign = work / "trusted", work / "foreign"
        try:
            fp = generate(trusted, "owner-test")
            wrong = generate(foreign, "foreign-test")
            ring = work / "public.gpg"
            # Include BOTH keys deliberately: a valid signature from the
            # foreign key must still be refused by the fingerprint policy.
            ring.write_bytes(gpg(trusted, "--export", fp) + gpg(foreign, "--export", wrong))
            original = work / "original"
            original.mkdir()
            files = []
            for name in ("fixture.pkg.tar.zst", "fixture.deb", "fixture.rpm",
                         "fixture.AppImage", "fixture.flatpak", "fixture-offline.tar.zst",
                         "fixture.cdx.json"):
                data = f"CI TEST ONLY; not an actual package: {name}\n".encode()
                (original / name).write_bytes(data)
                files.append({"name": name, "size": len(data),
                              "sha256": hashlib.sha256(data).hexdigest()})
            manifest = {"schema": 1, "project": "GameUnfold", "version": VERSION,
                        "source_revision": REVISION, "channel": "ci-test", "files": files}
            (original / MANIFEST).write_text(json.dumps(manifest) + "\n")
            sign(trusted, fp, original)
            check(original, ring, fp, "correct signature and complete fixture set", good=True)
            check(original, ring, fp, "wrong expected revision refused",
                  revision="0" * 40, expected="Unexpected revision")
            check(original, ring, fp, "test channel cannot be accepted as release",
                  channel="release", expected="Unexpected revision")

            def clone(label):
                root = work / label
                shutil.copytree(original, root)
                return root

            root = clone("payload-tamper")
            path = root / files[0]["name"]
            value = path.read_bytes()
            path.write_bytes(b"X" + value[1:])
            check(root, ring, fp, "same-size payload tamper refused", expected="Digest mismatch")
            root = clone("manifest-tamper")
            (root / MANIFEST).write_bytes((root / MANIFEST).read_bytes() + b"\n")
            check(root, ring, fp, "manifest tamper refused", expected="signature verification")
            root = clone("bad-signature")
            (root / SIG).write_bytes(b"not a signature")
            check(root, ring, fp, "invalid signature refused", expected="signature verification")
            root = clone("foreign-signature")
            sign(foreign, wrong, root)
            check(root, ring, fp, "valid foreign signature refused", expected="Signer does not match")
            root = clone("unsigned")
            (root / SIG).unlink()
            check(root, ring, fp, "missing signature refused", expected=SIG)
            root = clone("missing-payload")
            (root / files[0]["name"]).unlink()
            check(root, ring, fp, "missing payload refused", expected=files[0]["name"])
            root = clone("extra-payload")
            (root / "extra").write_text("unexpected")
            check(root, ring, fp, "unlisted payload refused", expected="Unexpected staging entries")
            root = clone("symlink")
            (root / files[0]["name"]).unlink()
            (root / files[0]["name"]).symlink_to(original / files[0]["name"])
            check(root, ring, fp, "symlink refused", expected="Not a regular file")
            for label, name, expected in (
                ("duplicate-name", files[0]["name"], "Unsafe or duplicate"),
                ("traversal", "../outside", "Unsafe or duplicate"),
                ("absolute", "/etc/passwd", "Unsafe or duplicate"),
            ):
                root = clone(label)
                data = copy.deepcopy(manifest)
                data["files"].append({**files[0], "name": name})
                (root / MANIFEST).write_text(json.dumps(data))
                sign(trusted, fp, root)
                check(root, ring, fp, f"signed {label} refused", expected=expected)
            root = clone("duplicate-json")
            (root / MANIFEST).write_text('{"schema":1,' + json.dumps(manifest)[1:])
            sign(trusted, fp, root)
            check(root, ring, fp, "signed duplicate JSON field refused", expected="Duplicate JSON")
            print("PASS: disposable-key manifest verification and negative scenarios")
        finally:
            for home in (trusted, foreign):
                if home.is_dir():
                    subprocess.run(["gpgconf", "--homedir", str(home), "--kill", "all"],
                                   check=False, stdout=subprocess.DEVNULL,
                                   stderr=subprocess.DEVNULL, timeout=10)


if __name__ == "__main__":
    main()
