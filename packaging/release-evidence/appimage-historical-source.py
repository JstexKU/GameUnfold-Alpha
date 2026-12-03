"""Recover exact missing Ubuntu sources from authenticated historical indexes."""
import hashlib
import json
import re
import runpy
import shutil
import subprocess
import sys
from pathlib import Path

PINS = {"icu": "74.2-1ubuntu3.1", "expat": "2.6.1-2ubuntu0.7",
        "libsndfile": "1.2.2-1ubuntu5.24.04.1"}
SNAPSHOTS = ("20261130T090000Z", "20261129T120000Z", "20261201T071000Z")
MAX_BYTES = 128 * 1024 * 1024


def digest(path):
    with path.open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def verify_files(directory, expected):
    assert sum(item["size"] for item in expected) <= MAX_BYTES
    assert {p.name for p in directory.iterdir()} == {item["name"] for item in expected}
    for item in expected:
        path = directory / item["name"]
        assert path.is_file() and not path.is_symlink()
        assert path.stat().st_size == item["size"] and digest(path) == item["sha256"]


def direct_icu(root, record):
    directory = record["directory"]
    assert re.fullmatch(r"pool/[a-zA-Z0-9+./_-]+", directory)
    assert ".." not in directory.split("/")
    expected = record["files"]
    assert sum(item["size"] for item in expected) <= MAX_BYTES
    origins = ["https://archive.ubuntu.com/ubuntu", "https://security.ubuntu.com/ubuntu",
               "https://snapshot.ubuntu.com/ubuntu/20261201T071000Z",
               "https://snapshot.ubuntu.com/ubuntu/20261130T090000Z"]
    destination = root / "direct-icu"
    for origin in origins:
        if destination.exists():
            shutil.rmtree(destination)
        destination.mkdir()
        ok = True
        for item in expected:
            name = item["name"]
            assert re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9.+~_-]*", name)
            path = destination / name
            url = f"{origin}/{directory}/{name}"
            result = subprocess.run(["curl", "--fail", "--location", "--proto", "=https",
                                     "--proto-redir", "=https", "--connect-timeout", "12",
                                     "--max-time", "120", "--max-filesize", str(item["size"]),
                                     "--silent", "--show-error", "--output", str(path), url],
                                    check=False)
            if (result.returncode or not path.is_file() or path.stat().st_size != item["size"]
                    or digest(path) != item["sha256"]):
                print("OPEN direct ICU candidate:", url, result.returncode, flush=True)
                ok = False
                break
        if ok:
            verify_files(destination, expected)
            (root / "icu.downloaded").write_text("direct-pinned\n")
            (root / "direct-origin.txt").write_text(origin + "\n")
            print("VERIFIED ICU direct pinned archive set", origin, flush=True)
            return
    print("OPEN: direct ICU archive set unavailable", flush=True)


def main():
    mode, location = sys.argv[1:]
    root = Path(location)
    data = json.loads((root / "input/appimage-source-availability.json").read_text())
    rows = {r["source"]: r for r in data["rows"] if r["source"] in PINS}
    assert {name: row["version"] for name, row in rows.items()} == PINS
    assert rows["icu"]["status"] == "EXACT_SOURCE_METADATA_FOUND"
    assert len(rows["icu"]["records"]) == 1
    assert all(rows[name]["status"] == "OPEN_EXACT_VERSION_NOT_INDEXED"
               for name in ("expat", "libsndfile"))
    if mode == "prepare":
        (root / "pins.tsv").write_text("".join(f"{n}\t{v}\n" for n, v in PINS.items()))
        return
    if mode == "direct":
        direct_icu(root, rows["icu"]["records"][0])
        return
    assert mode == "verify"
    helpers = runpy.run_path(str(Path(__file__).with_name("appimage-source-availability.py")))
    output = root / "reports"
    diagnostics = output / "diagnostics"
    diagnostics.mkdir()
    successful = []
    for snapshot in SNAPSHOTS:
        attempt = root / "attempts" / snapshot
        if not attempt.exists():
            continue
        target = diagnostics / snapshot
        target.mkdir()
        shutil.copyfile(attempt / "update.log", target / "update.log")
        if (attempt / "index-ok").is_file():
            successful.append(snapshot)
        for name in PINS:
            directory = attempt / name
            if directory.is_dir():
                dest = target / name
                dest.mkdir()
                for file in ("metadata.txt", "query.log", "download.log"):
                    if (directory / file).is_file():
                        shutil.copyfile(directory / file, dest / file)
    results = []
    for name, version in PINS.items():
        result = {"source": name, "version": version, "status": "OPEN_SNAPSHOT_NOT_RECOVERED",
                  "build_correspondence": "OPEN"}
        marker = root / f"{name}.downloaded"
        if marker.is_file() and marker.read_text().strip() == "direct-pinned":
            assert name == "icu"
            record = rows[name]["records"][0]
            directory = root / "direct-icu"
            verify_files(directory, record["files"])
            target = output / "verified-sources" / name
            shutil.copytree(directory, target)
            verify_files(target, record["files"])
            result.update(status="EXACT_ARCHIVE_BYTES_VERIFIED",
                          direct_origin=(root / "direct-origin.txt").read_text().strip(),
                          authenticated_record=record)
        elif marker.is_file():
            snapshot = marker.read_text().strip()
            assert snapshot in successful
            directory = root / "attempts" / snapshot / name
            metadata = list(helpers["paragraphs"]((directory / "metadata.txt").read_text()))
            matches = [helpers["files"](r) for r in metadata
                       if r.get("Package") == name and r.get("Version") == version]
            unique = {json.dumps(item, sort_keys=True) for item in matches}
            assert len(unique) == 1
            record = json.loads(unique.pop())
            if name == "icu":
                assert record == rows[name]["records"][0], "ICU historical source hash mismatch"
            verify_files(directory / "files", record["files"])
            target = output / "verified-sources" / name
            shutil.copytree(directory / "files", target)
            verify_files(target, record["files"])
            result.update(status="EXACT_ARCHIVE_BYTES_VERIFIED", snapshot=snapshot,
                          authenticated_record=record)
        results.append(result)
        print(result["status"], name, version)
    (output / "historical-source-recovery.json").write_text(json.dumps({
        "rows": results, "successful_snapshot_indexes": successful, "release_status": "NO-GO",
        "limits": ["Bounded official Ubuntu snapshot search, not exhaustive archive availability",
                   "Exact source archive hashes are not reproducible build proof",
                   "Missing versions remain OPEN; no substitution"],
    }, indent=2, sort_keys=True) + "\n")
    print("RECOVERED", sum(r["status"] == "EXACT_ARCHIVE_BYTES_VERIFIED" for r in results), "of 3")
    assert successful, "No authenticated snapshot index available; remaining recovery blocked"


if __name__ == "__main__":
    main()
