"""Bounded parallel verification of remaining Ubuntu and cached runtime source candidates."""
import hashlib
import json
import re
import runpy
import shutil
import sys
from pathlib import Path

SHARDS = 5
MAX_BYTES = 256 * 1024 * 1024
PREVIOUS = {
    "python3.12", "libtorrent-rasterbar", "acl", "zlib",
    "openssl", "sqlite3", "krb5", "libarchive", "libxcrypt", "libgcrypt20",
    "libgpg-error", "libcap2", "libffi", "bzip2", "xz-utils", "lz4",
    "libzstd", "nettle", "pcre2",
}
MISSING = {"expat": "2.6.1-2ubuntu0.7", "libsndfile": "1.2.2-1ubuntu5.24.04.1"}


def write_json(path, data):
    path.write_text(json.dumps(data, indent=2, sort_keys=True) + "\n")


def digest(path, algorithm="sha256"):
    with path.open("rb") as handle:
        return hashlib.file_digest(handle, algorithm).hexdigest()


def plan(root):
    rows = json.loads((root / "input/appimage-source-availability.json").read_text())["rows"]
    assert len(rows) == len({row["source"] for row in rows}) == 71
    found = {}
    missing = {}
    for row in rows:
        name, version = row["source"], row["version"]
        assert re.fullmatch(r"[a-z0-9][a-z0-9+.-]*", name)
        assert re.fullmatch(r"[0-9][a-zA-Z0-9.+:~\-]*", version)
        if row["status"] == "OPEN_EXACT_VERSION_NOT_INDEXED":
            missing[name] = version
            continue
        assert row["status"] == "EXACT_SOURCE_METADATA_FOUND"
        assert len(row["records"]) == 1
        files = row["records"][0]["files"]
        assert len({f["name"] for f in files}) == len(files)
        assert sum(f["name"].endswith(".dsc") for f in files) == 1
        for item in files:
            assert re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9.+~_-]*", item["name"])
            assert re.fullmatch(r"[a-f0-9]{64}", item["sha256"])
            assert 0 < item["size"] <= MAX_BYTES
        found[name] = {"source": name, "version": version, "files": files,
                       "bytes": sum(item["size"] for item in files)}
    assert missing == MISSING and len(found) == 69 and PREVIOUS <= found.keys()
    pending = sorted((row for name, row in found.items() if name not in PREVIOUS),
                     key=lambda row: (-row["bytes"], row["source"]))
    assert len(pending) == 50
    groups = [[] for _ in range(SHARDS)]
    loads = [0] * SHARDS
    for row in pending:
        index = min(range(SHARDS), key=lambda i: (loads[i], i))
        groups[index].append(row)
        loads[index] += row["bytes"]
    assert all(0 < size <= MAX_BYTES for size in loads), loads
    return {"groups": groups, "bytes_by_shard": loads, "previous": sorted(PREVIOUS),
            "missing_historical": MISSING, "release_status": "NO-GO"}


def verify_files(directory, expected):
    assert {p.name for p in directory.iterdir()} == {item["name"] for item in expected}
    for item in expected:
        path = directory / item["name"]
        assert path.is_file() and not path.is_symlink()
        assert path.stat().st_size == item["size"]
        assert digest(path) == item["sha256"]


def ubuntu(mode, root, shard):
    assert 0 <= shard < SHARDS
    assignment = plan(root)
    rows = assignment["groups"][shard]
    output = root / "reports"
    write_json(output / "source-plan.json", assignment)
    if mode == "prepare":
        (root / "pins.tsv").write_text("".join(
            f"{row['source']}\t{row['version']}\n" for row in rows))
        print("SHARD", shard, "packages", len(rows), "bytes", assignment["bytes_by_shard"][shard])
        return
    assert mode == "verify"
    results = []
    for row in rows:
        name = row["source"]
        directory = root / "downloads" / name
        code = int((root / "status" / name).read_text())
        record = {**row, "download_exit_code": code, "build_correspondence": "OPEN"}
        if code:
            record["status"] = "OPEN_DOWNLOAD_FAILED"
        else:
            try:
                verify_files(directory, row["files"])
                dest = output / "verified-sources" / name
                shutil.copytree(directory, dest)
                verify_files(dest, row["files"])
            except (AssertionError, OSError) as exc:
                record["status"] = "OPEN_VERIFICATION_FAILED"
                record["error"] = str(exc)
                failed = output / "verified-sources" / name
                if failed.exists():
                    shutil.rmtree(failed)
            else:
                record["status"] = "EXACT_ARCHIVE_BYTES_VERIFIED"
        results.append(record)
        print(record["status"], name, row["version"], row["bytes"])
    write_json(output / "source-results.json", {
        "shard": shard, "rows": results, "release_status": "NO-GO",
        "limits": ["Pinned authenticated source index hashes, not reproducible build proof",
                   "No extraction, compilation or redistribution clearance"],
    })
    verified = sum(r["status"] == "EXACT_ARCHIVE_BYTES_VERIFIED" for r in results)
    print("SHARD", shard, "verified", verified, "of", len(results))
    assert verified == len(results), "One or more exact archives remain open"


def runtime(root, cache):
    output = root / "reports"
    scripts = Path(__file__).parent
    groups = [
        ("appimage-runtime-dependency-notices.py", "runtime-source-notices", "sha256"),
        ("appimage-runtime-alpine-notices.py", "runtime-alpine-source-notices", "sha512"),
    ]
    results = []
    for script, directory, algorithm in groups:
        pins = runpy.run_path(str(scripts / script))["PINS"]
        for name, expected in sorted(pins.items()):
            source = cache / directory / f"{expected}-{name}"
            record = {"name": name, "algorithm": algorithm, "digest": expected,
                      "exact_build_correspondence": "OPEN", "status": "OPEN_CACHE_UNAVAILABLE"}
            if source.is_file() and not source.is_symlink():
                if digest(source, algorithm) == expected:
                    target = output / "runtime-source-candidates" / name
                    target.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copyfile(source, target)
                    assert digest(target, algorithm) == expected
                    record["status"] = "VERIFIED_RECIPE_ARCHIVE_CANDIDATE"
                else:
                    record["status"] = "OPEN_CACHE_DIGEST_MISMATCH"
            print(record["status"], name)
            results.append(record)
    assert len(results) == 6
    recipes = scripts.parent.parent / "docs/release-evidence/appimage-runtime-20251108"
    shutil.copytree(recipes, output / "upstream-runtime-recipes")
    write_json(output / "runtime-source-results.json", {
        "rows": results, "release_status": "NO-GO",
        "limits": ["Cache-only upstream archive candidates, not exact Alpine package revisions",
                   "Static libfuse relink/source requirements and exact build provenance remain OPEN"],
    })


if __name__ == "__main__":
    mode, location, argument = sys.argv[1:]
    if mode == "runtime":
        runtime(Path(location), Path(argument))
    else:
        ubuntu(mode, Path(location), int(argument))
