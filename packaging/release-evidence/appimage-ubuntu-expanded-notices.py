"""Compare historical AppImage ELF hashes with exact Ubuntu binary package candidates."""
import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path


def main():
    source, packages, output = map(Path, sys.argv[1:])
    report = json.loads(source.read_text())
    rows = report["rows"]
    assert len(rows) == 376
    output.mkdir(parents=True, exist_ok=True)
    results = {}
    owners = {}
    candidates = {p["name"]: p["version"] for row in rows
                  for p in row["installed_package_candidates"]}
    previous = json.loads((source.parent / "ubuntu-native-notices.json").read_text())
    assert len(previous["packages"]) == 50
    assert sum(bool(row["matches"]) for row in previous["native_matches"]) == 53
    candidates = {name: version for name, version in report["package_list"].items()
                  if name not in previous["packages"]}
    for name, version in sorted(candidates.items()):
        assert re.fullmatch(r"[a-z0-9][a-z0-9+.-]*", name)
        archive = packages / (name + ".deb")
        if not archive.is_file():
            results[name] = {"version": version, "status": "OPEN_PACKAGE_UNAVAILABLE"}
            continue
        def field(key, archive=archive):
            return subprocess.check_output(["dpkg-deb", "-f", str(archive), key], text=True).strip()
        assert field("Package") == name and field("Version") == version
        assert field("Architecture") in ("amd64", "all")
        dest = packages / "extracted" / name
        dest.mkdir(parents=True, exist_ok=True)
        subprocess.run(["dpkg-deb", "-x", str(archive), str(dest)], check=True)
        notices = {}
        for file in sorted(dest.rglob("*")):
            if file.is_symlink() or not file.is_file():
                continue
            with file.open("rb") as handle:
                elf = handle.read(4) == b"\x7fELF"
                handle.seek(0)
                digest = hashlib.file_digest(handle, "sha256").hexdigest()
            rel = file.relative_to(dest).as_posix()
            if elf:
                owners.setdefault(digest, []).append({"package": name, "version": version, "path": rel})
            if file.name.lower() in ("copyright", "license", "copying", "notice"):
                raw = file.read_bytes()
                if len(raw) > 8 * 1024 * 1024:
                    raise ValueError(f"Oversized notice: {rel}")
                target = output / "original-notices" / name / rel
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(raw)
                notices[rel] = digest
        with archive.open("rb") as handle:
            archive_hash = hashlib.file_digest(handle, "sha256").hexdigest()
        results[name] = {"version": version, "archive_sha256": archive_hash,
                         "source_field": field("Source"), "notices": notices,
                         "status": "OPEN_NOTICE_REVIEW"}
    prior = {row["path"]: row for row in previous["native_matches"]}
    matched = []
    for row in rows:
        if row["status"] in ("QT_REVIEW_OPEN", "CPYTHON_REVIEW_OPEN"):
            continue
        matches = prior[row["path"]]["matches"] + owners.get(row["sha256"], [])
        matched.append({"path": row["path"], "sha256": row["sha256"], "matches": matches,
                        "status": "EXACT_BYTES_SOURCE_REVIEW_OPEN" if matches else "OPEN_UNMATCHED"})
    assert len(matched) == 94
    (output / "ubuntu-native-expanded-notices.json").write_text(json.dumps({
        "packages": previous["packages"] | results, "native_matches": matched,
        "limits": ["APT authenticated exact version candidates, not proof of original download transaction",
                   "Matching binary bytes establish candidate ownership, not license clearance",
                   "Missing historical packages and notices remain OPEN; no substitution of newer versions"],
    }, indent=2, sort_keys=True) + "\n")
    print("PASS: reviewed 94 non-Qt non-CPython ELF occurrences")
    print("Additional candidate packages:", len(candidates))
    print("Available exact versions:", sum("archive_sha256" in x for x in results.values()))
    print("Exact binary matches:", sum(bool(x["matches"]) for x in matched))


if __name__ == "__main__":
    main()
