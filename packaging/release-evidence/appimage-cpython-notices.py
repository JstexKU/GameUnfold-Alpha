"""Collect exact historical CPython package notices and binary ownership evidence."""
import hashlib
import json
import subprocess
import sys
from pathlib import Path


def main():
    source, packages, output = map(Path, sys.argv[1:])
    report = json.loads(source.read_text())
    rows = [r for r in report["rows"] if r["status"] == "CPYTHON_REVIEW_OPEN"]
    assert len(rows) == 47
    pins = {n: v for n, v in report["package_list"].items() if n.startswith(("python3.12", "libpython3.12"))}
    assert "python3.12-minimal" in pins and "libpython3.12-stdlib" in pins
    output.mkdir(parents=True, exist_ok=True)
    metadata = {}
    owners = {}
    for name, version in sorted(pins.items()):
        archive = packages / (name + ".deb")
        if not archive.is_file():
            metadata[name] = {"version": version, "status": "OPEN_PACKAGE_UNAVAILABLE"}
            continue

        def field(key, archive=archive):
            return subprocess.check_output(["dpkg-deb", "-f", str(archive), key], text=True).strip()

        assert field("Package") == name and field("Version") == version
        assert field("Architecture") in ("amd64", "all")
        dest = packages / "extracted" / name
        dest.mkdir(parents=True, exist_ok=True)
        subprocess.run(["dpkg-deb", "-x", str(archive), str(dest)], check=True)
        notices = {}
        stdlib = {}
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
            if rel.startswith("usr/lib/python3.12/"):
                stdlib[rel] = digest
            if file.name.lower().startswith(("copyright", "license", "copying", "notice")):
                raw = file.read_bytes()
                if len(raw) > 8 * 1024 * 1024:
                    raise ValueError(f"Oversized notice: {rel}")
                target = output / "original-notices" / name / rel
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(raw)
                notices[rel] = digest
        with archive.open("rb") as handle:
            archive_hash = hashlib.file_digest(handle, "sha256").hexdigest()
        metadata[name] = {"version": version, "archive_sha256": archive_hash,
                          "source_field": field("Source"), "notices": notices,
                          "stdlib_file_hashes": stdlib, "status": "OPEN_NOTICE_REVIEW"}
    matches = [{"path": row["path"], "sha256": row["sha256"],
                "matches": owners.get(row["sha256"], [])} for row in rows]
    (output / "cpython-notices.json").write_text(json.dumps({
        "packages": metadata, "native_matches": matches,
        "limits": ["Exact package candidates from historical build list, not original transaction proof",
                   "Standard library package file hashes not yet compared to AppImage payload",
                   "CPython upstream and distro patches, symlinked notices and embedded third-party code require review",
                   "No redistribution clearance"],
    }, indent=2, sort_keys=True) + "\n")
    print("PASS: CPython ELF occurrences reviewed:", len(matches))
    print("Exact package candidates available:", sum("archive_sha256" in x for x in metadata.values()))
    print("Exact CPython ELF matches:", sum(bool(row["matches"]) for row in matches))
    print("Original notice files:", sum(len(x.get("notices", {})) for x in metadata.values()))


if __name__ == "__main__":
    main()
