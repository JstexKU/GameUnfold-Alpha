"""Finalize or verify an exact, unsigned development-only Arch artifact."""
import argparse
import hashlib
import json
import re
from pathlib import Path

REPORTS = {
    "SRCINFO", "source-revision.txt", "package-info.txt", "package-files.txt",
    "lifecycle.txt", "INSTALL.md",
}
MANIFEST = "build-manifest.json"
CHECKSUMS = "SHA256SUMS"


def regular_files(root):
    files = {}
    for path in root.iterdir():
        if path.is_symlink() or not path.is_file():
            raise ValueError(f"Unexpected artifact entry: {path.name}")
        files[path.name] = path
    return files


def expected_files(version):
    if not re.fullmatch(r"(?:0|[1-9][0-9]*)(?:\.(?:0|[1-9][0-9]*)){2}(?:a[1-9][0-9]*)?", version):
        raise ValueError("Invalid package version")
    return REPORTS | {f"gameunfold-{version}-1-x86_64.pkg.tar.zst"}


def manifest(version, revision):
    if not re.fullmatch(r"[0-9a-f]{40}", revision):
        raise ValueError("Invalid source revision")
    return {
        "project": "GameUnfold",
        "version": version,
        "pkgrel": 1,
        "arch": "x86_64",
        "source_revision": revision,
        "distribution": "development-only",
        "signed": False,
        "public_release": False,
    }


def check_inputs(files, version, revision):
    if files["source-revision.txt"].read_text(encoding="ascii").strip() != revision:
        raise ValueError("Source revision mismatch")
    if "PASS: install, pkgrel upgrade, uninstall, reinstall; six XDG/game fixtures preserved." not in (
        files["lifecycle.txt"].read_text(encoding="utf-8").splitlines()
    ):
        raise ValueError("Missing successful lifecycle report")
    if not all(files[name].stat().st_size for name in expected_files(version)):
        raise ValueError("Empty artifact file")


def checksums(files):
    lines = []
    for name, path in sorted(files.items()):
        if name == CHECKSUMS:
            continue
        with path.open("rb") as source:
            digest = hashlib.file_digest(source, "sha256").hexdigest()
        lines.append(f"{digest}  {name}\n")
    return "".join(lines)


def finalize(root, version, revision):
    metadata = manifest(version, revision)
    files = regular_files(root)
    if set(files) != expected_files(version):
        raise ValueError("Unexpected or missing development artifact files")
    check_inputs(files, version, revision)
    (root / MANIFEST).write_text(json.dumps(metadata, indent=2) + "\n", encoding="utf-8")
    (root / CHECKSUMS).write_text(checksums(regular_files(root)), encoding="ascii")
    verify(root, version, revision)


def verify(root, version, revision):
    files = regular_files(root)
    if set(files) != expected_files(version) | {MANIFEST, CHECKSUMS}:
        raise ValueError("Unexpected or missing development artifact files")
    if json.loads(files[MANIFEST].read_text(encoding="utf-8")) != manifest(version, revision):
        raise ValueError("Build manifest mismatch")
    check_inputs(files, version, revision)
    if files[CHECKSUMS].read_text(encoding="ascii") != checksums(files):
        raise ValueError("Artifact checksum mismatch")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("version")
    parser.add_argument("revision")
    parser.add_argument("--verify", action="store_true")
    args = parser.parse_args()
    action = verify if args.verify else finalize
    action(args.directory.resolve(strict=True), args.version, args.revision)
    print("PASS: exact unsigned development artifact, revision and SHA-256 verified.")


if __name__ == "__main__":
    main()
