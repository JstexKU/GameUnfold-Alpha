"""Prepare and test an unsigned, private Alpha signing rehearsal from pinned evidence."""
import hashlib
import json
import runpy
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from review_alpha_candidate import fetch
from verify_alpha_baseline import ROOT, api, require

VERIFY = runpy.run_path(str(ROOT / "packaging/release-evidence/verify-release-manifest.py"))


def digest(path):
    with path.open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def gpg(home, *args):
    return subprocess.check_output(
        ["gpg", "--homedir", str(home), "--batch", "--no-tty", *args], timeout=60,
    )


def main(work):
    pin = json.loads((ROOT / "docs/release-evidence/alpha-candidate.json").read_text())
    review_pin = json.loads((ROOT / "docs/release-evidence/alpha-review-pin.json").read_text())
    rev, version = pin["revision"], pin["version"]
    run = api(f"actions/runs/{review_pin['run']}")
    require(run["conclusion"] == "success" and run["head_sha"] == review_pin["revision"],
            "Review CI mismatch")
    arch = fetch(work, "arch", pin["artifacts"]["arch"], pin["runs"]["arch"])
    reviewed = fetch(work, "review", review_pin, review_pin["run"])
    report = json.loads((reviewed / "candidate-review.json").read_text())
    require(report["revision"] == rev and report["version"] == version
            and report["publication"] == "BLOCKED", "Candidate review identity mismatch")
    name = f"gameunfold-{version}-1-x86_64.pkg.tar.zst"
    require(digest(arch / name) == report["package_sha256"], "Package hash mismatch")
    source = f"gameunfold-{version}.tar.gz"
    require(digest(reviewed / source) == report["source_sha256"]
            and digest(reviewed / "PKGBUILD") == report["recipe_sha256"], "Source identity mismatch")
    output = work / "reports"
    output.mkdir()
    # Report actual outstanding direct advisory records, not just match counts.
    for row in report["native_direct_dependencies"]:
        if row["advisories"]:
            print("DIRECT REVIEW", json.dumps(row, sort_keys=True), flush=True)
    (output / "native-direct-review.json").write_text(json.dumps(
        report["native_direct_dependencies"], indent=2, sort_keys=True) + "\n")
    with tempfile.TemporaryDirectory(prefix="gu-alpha-signing-", dir=work) as directory:
        tmp = Path(directory)
        home, stage = tmp / "gpg", tmp / "stage"
        home.mkdir(mode=0o700)
        stage.mkdir()
        try:
            gpg(home, "--pinentry-mode", "loopback", "--passphrase", "",
                "--quick-generate-key", "GameUnfold disposable Alpha CI", "ed25519", "sign", "1d")
            listing = gpg(home, "--with-colons", "--list-secret-keys").decode()
            fingerprint = next(line.split(":")[9] for line in listing.splitlines()
                               if line.startswith("fpr:"))
            keyring = tmp / "public.gpg"
            keyring.write_bytes(gpg(home, "--export", fingerprint))
            for origin, filename in ((arch, name), (reviewed, source),
                                     (reviewed, "PKGBUILD"), (reviewed, "candidate-review.json")):
                shutil.copyfile(origin / filename, stage / filename)
            package = stage / name
            sig = stage / (name + ".sig")
            gpg(home, "--local-user", fingerprint, "--digest-algo", "SHA256",
                "--output", str(sig), "--detach-sign", str(package))
            VERIFY["verified_manifest"](package.read_bytes(), sig.read_bytes(), keyring, fingerprint)
            manifest = {
                "schema": 1, "project": "GameUnfold", "version": version,
                "source_revision": rev, "channel": "ci-test",
                "files": [{"name": p.name, "size": p.stat().st_size, "sha256": digest(p)}
                          for p in sorted(stage.iterdir())],
            }
            path = stage / "release-manifest.json"
            path.write_text(json.dumps(manifest, indent=2) + "\n")
            gpg(home, "--local-user", fingerprint, "--digest-algo", "SHA256",
                "--output", str(stage / "release-manifest.json.sig"), "--detach-sign", str(path))
            VERIFY["verify"](stage, keyring, fingerprint, rev, version, "ci-test")
            for channel in ("release", "private-preview"):
                try:
                    VERIFY["verify"](stage, keyring, fingerprint, rev, version, channel)
                except ValueError:
                    pass
                else:
                    raise ValueError("CI-test signature accepted for another channel")
            package.write_bytes(b"X" + package.read_bytes()[1:])
            try:
                VERIFY["verify"](stage, keyring, fingerprint, rev, version, "ci-test")
            except ValueError:
                pass
            else:
                raise ValueError("Modified package accepted")
        finally:
            subprocess.run(["gpgconf", "--homedir", str(home), "--kill", "all"],
                           check=False, timeout=15)
    result = {"revision": rev, "version": version, "package_sha256": report["package_sha256"],
              "source_sha256": report["source_sha256"], "status": "CI_TEST_ONLY",
              "production_signing": "OPEN", "physical_acceptance": "OPEN",
              "publication": "BLOCKED", "remaining_review": report["open"]}
    (output / "signing-rehearsal.json").write_text(json.dumps(result, indent=2) + "\n")
    print("PASS: actual package detached signature and signed manifest rehearsal")
    print("PASS: wrong channel and modified package refused; no production key or signatures retained")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
