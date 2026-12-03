"""Review exact pinned wheels without installing or importing their code."""
import hashlib
import json
import re
import sys
import zipfile
from email.parser import Parser
from pathlib import Path, PurePosixPath


def main():
    source, wheels, output = map(Path, sys.argv[1:])
    report = json.loads(source.read_text())
    lock = report["wheel_lock"]
    assert len(lock) == 5
    output.mkdir(parents=True, exist_ok=True)
    records, owners = {}, {}
    for name, entry in sorted(lock.items()):
        filename = entry["filename"]
        assert Path(filename).name == filename
        path = wheels / filename
        with path.open("rb") as handle:
            assert hashlib.file_digest(handle, "sha256").hexdigest() == entry["digests"]["sha256"]
        notices, metadata = {}, []
        with zipfile.ZipFile(path) as archive:
            assert len(archive.namelist()) == len(set(archive.namelist()))
            for member in archive.infolist():
                rel = PurePosixPath(member.filename)
                assert not rel.is_absolute() and ".." not in rel.parts
                if member.is_dir():
                    continue
                assert member.file_size <= 512 * 1024 * 1024
                with archive.open(member) as handle:
                    elf = handle.read(4) == b"\x7fELF"
                if elf:
                    with archive.open(member) as handle:
                        digest = hashlib.file_digest(handle, "sha256").hexdigest()
                    owners.setdefault(digest, []).append({"wheel": name, "path": str(rel)})
                if rel.name == "METADATA" and ".dist-info/" in str(rel):
                    msg = Parser().parsestr(archive.read(member).decode("utf-8"))
                    metadata.append({"path": str(rel), "name": msg["Name"], "version": msg["Version"],
                                     "license": msg.get("License"), "expression": msg.get("License-Expression"),
                                     "classifiers": [c for c in msg.get_all("Classifier", []) if c.startswith("License ::")],
                                     "license_files": msg.get_all("License-File", [])})
                if re.match(r"(?i)^(license|copying|copyright|notice|authors)(?:[._-]|$|[0-9])", rel.name) or "licenses" in rel.parts:
                    assert member.file_size <= 8 * 1024 * 1024
                    raw = archive.read(member)
                    dest = output / "original-notices" / name / str(rel)
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    with dest.open("xb") as handle:
                        handle.write(raw)
                    notices[str(rel)] = hashlib.sha256(raw).hexdigest()
        primary = [m for m in metadata if len(PurePosixPath(m["path"]).parts) == 2]
        assert len(primary) == 1, (name, [m["path"] for m in metadata])
        assert re.sub(r"[-_.]+", "-", primary[0]["name"]).lower() == name.lower()
        assert primary[0]["version"] == filename.split("-")[1]
        vendored = [m for m in metadata if m not in primary]
        print("Wheel:", name, "nested metadata records:", len(vendored))
        records[name] = {"filename": filename, "archive_sha256": entry["digests"]["sha256"],
                         "metadata": primary[0], "vendored_metadata": vendored, "notices": notices}
        print("Wheel:", name, "notice candidates:", len(notices))
    rows = report["qt_rows"] + report["remaining_native"]
    assert len(rows) == 253
    matched = [{"path": row["path"], "sha256": row["sha256"],
                "wheel_matches": owners.get(row["sha256"], [])} for row in rows]
    (output / "flatpak-wheel-notices.json").write_text(json.dumps({
        "wheels": records, "native_matches": matched,
        "limits": ["Exact wheel archive hashes checked against historical build lock",
                   "Unmatched native files may be modified by packaging or originate outside wheels",
                   "Source correspondence, embedded third-party code and applicable notices remain OPEN",
                   "No redistribution clearance"],
    }, indent=2, sort_keys=True) + "\n")
    print("PASS: five original wheels verified")
    print("Exact ELF matches:", sum(bool(row["wheel_matches"]) for row in matched))
    print("Original notice candidates:", sum(len(r["notices"]) for r in records.values()))


if __name__ == "__main__":
    main()
