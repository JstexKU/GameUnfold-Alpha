"""Extract regular license notice candidates from the exact cached Arch snapshot."""
import hashlib
import json
import re
import subprocess
import sys
import tarfile
from pathlib import Path, PurePosixPath


def digest(path):
    with path.open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def main():
    source, cache, output = map(Path, sys.argv[1:])
    report = json.loads(source.read_text())
    assert report["snapshot"] == "2026/11/26"
    assert len(report["packages"]) == 322
    assert sum(p["size"] for p in report["packages"]) == 397300691
    output.mkdir(parents=True, exist_ok=True)
    records = {}
    for package in report["packages"]:
        name = package["name"]
        assert re.fullmatch(r"[a-z0-9@._+:-]+", name)
        filename = package["url"].rsplit("/", 1)[-1]
        assert re.fullmatch(r"[A-Za-z0-9@._+:%~-]+\.pkg\.tar\.(?:zst|xz|gz)", filename)
        path = cache / filename
        signature = cache / (filename + ".sig")
        assert path.is_file() and not path.is_symlink()
        assert signature.is_file() and not signature.is_symlink()
        assert path.stat().st_size == package["size"]
        assert digest(path) == package["sha256"]
        assert digest(signature) == package["signature_sha256"]
        candidates = {str(PurePosixPath(p)) for p in package["notice_path_candidates"]}
        notices, links = {}, {}
        # Stream decompressed tar; do not extract executable payload or follow links.
        codec = {"zst": ["zstd", "-dc", "--"], "xz": ["xz", "-dc", "--"],
                 "gz": ["gzip", "-dc", "--"]}[path.suffix[1:]]
        with subprocess.Popen([*codec, str(path)], stdout=subprocess.PIPE) as process:
            assert process.stdout is not None
            with tarfile.open(fileobj=process.stdout, mode="r|") as archive:
                for member in archive:
                    rel = PurePosixPath(member.name)
                    assert not rel.is_absolute() and ".." not in rel.parts
                    key = str(rel)
                    if key not in candidates:
                        continue
                    if member.issym() or member.islnk():
                        links[key] = {"target": member.linkname, "type": "symlink" if member.issym() else "hardlink"}
                        continue
                    if not member.isfile():
                        continue
                    assert member.size <= 16 * 1024 * 1024
                    handle = archive.extractfile(member)
                    assert handle is not None
                    with handle:
                        raw = handle.read()
                    dest = output / "original-notices" / name / key
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    with dest.open("xb") as target:
                        target.write(raw)
                    notices[key] = hashlib.sha256(raw).hexdigest()
            # Drain trailing tar padding before checking decompressor exit.
            while process.stdout.read(1024 * 1024):
                pass
            assert process.wait() == 0
        records[name] = {"version": package["version"], "archive_sha256": package["sha256"],
                         "signature_sha256": package["signature_sha256"],
                         "declared_licenses": package["declared_licenses"],
                         "notices": notices, "notice_links": links,
                         "status": "OPEN_LICENSE_SCOPE"}
        print("Package:", name, "regular notices:", len(notices), "links:", len(links), flush=True)
    assert len(records) == 322
    (output / "offline-original-notices.json").write_text(json.dumps({
        "snapshot": report["snapshot"], "packages": records,
        "limits": ["Exact package and signature bytes match historical signature-verified report",
                   "No new signature trust decision; no package installation or source verification",
                   "Common licenses, symlink targets, embedded code and redistribution obligations remain OPEN"],
    }, indent=2, sort_keys=True) + "\n")
    print("PASS: 322 cached package and signature hashes verified")
    print("Original notice files:", sum(len(r["notices"]) for r in records.values()))
    print("Packages without regular notices:", sum(not r["notices"] for r in records.values()))
    print("Notice links:", sum(len(r["notice_links"]) for r in records.values()))


if __name__ == "__main__":
    main()
