"""Verify reviewed resource bytes and report limited Git authorship evidence."""
import hashlib
import json
import subprocess
from pathlib import Path


def blob(data):
    return hashlib.sha1(f"blob {len(data)}\0".encode() + data, usedforsecurity=False).hexdigest()


def main():
    root = Path(__file__).resolve().parents[2]
    evidence = json.loads((root / "docs/release-evidence/resource-rights.json").read_text())
    for name, digest in evidence["resources"].items():
        assert blob((root / name).read_bytes()) == digest, name
    fixtures = json.loads((root / "tests/fixtures/libarchive/rar-fixtures.json").read_text())
    assert set(fixtures) == set(evidence["fixture_git_blob_sha1"])
    for name, text in fixtures.items():
        assert blob(text.encode()) == evidence["fixture_git_blob_sha1"][name], name
    authors = subprocess.check_output(
        ["git", "-C", str(root), "log", "--format=%an"], text=True
    ).splitlines()
    print("PASS: five resource blobs and five exact upstream fixture identities")
    print("Recorded distinct Git author names:", len(set(authors)))
    print("Recorded commits:", len(authors))
    print("OPEN: contributor and logo rights; per-fixture license applicability")


if __name__ == "__main__":
    main()
