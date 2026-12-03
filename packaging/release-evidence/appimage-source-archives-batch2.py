"""Download-plan and SHA256 verification for a bounded historical source batch."""
import hashlib
import json
import re
import shutil
import sys
from pathlib import Path

BATCH = ("openssl", "sqlite3", "krb5", "libarchive", "libxcrypt", "libgcrypt20",
         "libgpg-error", "libcap2", "libffi", "bzip2", "xz-utils", "lz4", "libzstd", "nettle", "pcre2")
MAX_BYTES = 128 * 1024 * 1024


def selected(root):
    rows = json.loads((root / "input/appimage-source-availability.json").read_text())["rows"]
    assert len(rows) == 71
    pins = {}
    for row in rows:
        name = row["source"]
        if name not in BATCH:
            continue
        assert name not in pins
        assert row["status"] == "EXACT_SOURCE_METADATA_FOUND"
        assert re.fullmatch(r"[0-9][a-zA-Z0-9.+:~\-]*", row["version"])
        assert len(row["records"]) == 1
        files = row["records"][0]["files"]
        assert len({f["name"] for f in files}) == len(files)
        assert sum(f["name"].endswith(".dsc") for f in files) == 1
        for item in files:
            assert re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9.+~_-]*", item["name"])
            assert re.fullmatch(r"[a-f0-9]{64}", item["sha256"])
            assert 0 < item["size"] <= MAX_BYTES
        pins[name] = row
    assert set(pins) == set(BATCH)
    assert sum(f["size"] for row in pins.values() for f in row["records"][0]["files"]) <= MAX_BYTES
    return pins


def verify_files(directory, expected):
    assert {p.name for p in directory.iterdir()} == {f["name"] for f in expected}
    for item in expected:
        path = directory / item["name"]
        assert path.is_file() and not path.is_symlink()
        assert path.stat().st_size == item["size"]
        with path.open("rb") as handle:
            assert hashlib.file_digest(handle, "sha256").hexdigest() == item["sha256"], path


def main():
    mode, location = sys.argv[1:]
    root = Path(location)
    pins = selected(root)
    if mode == "prepare":
        (root / "pins.tsv").write_text("".join(f"{n}\t{pins[n]['version']}\n" for n in BATCH))
        return
    assert mode == "verify"
    verified = []
    output = root / "reports"
    for name in BATCH:
        row = pins[name]
        expected = row["records"][0]["files"]
        directory = root / "downloads" / name
        verify_files(directory, expected)
        dest = output / "verified-sources" / name
        shutil.copytree(directory, dest)
        verify_files(dest, expected)
        verified.append({"source": name, "version": row["version"], "files": expected,
                         "status": "EXACT_ARCHIVE_BYTES_VERIFIED",
                         "build_correspondence": "OPEN"})
        print("VERIFIED", name, row["version"], sum(f["size"] for f in expected))
    (output / "appimage-source-archives.json").write_text(json.dumps({
        "rows": verified, "remaining_candidates_after_batches_1_and_2": 71 - 4 - len(verified),
        "release_status": "NO-GO",
        "limits": ["Exact source archive SHA256 and size match authenticated historical index evidence",
                   "No extraction, compilation, binary build correspondence or legal clearance",
                   "Private CI evidence only; not a public release"],
    }, indent=2, sort_keys=True) + "\n")
    print("PASS: verified", len(verified), "exact source archive sets")


if __name__ == "__main__":
    main()
