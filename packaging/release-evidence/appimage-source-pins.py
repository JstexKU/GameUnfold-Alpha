"""Identify exact Ubuntu source package candidates from historical binary matches."""
import json
import re
import sys
from pathlib import Path


def source_pin(name, metadata):
    version = metadata["version"]
    field = metadata["source_field"].strip()
    if not field:
        return name, version
    match = re.fullmatch(r"([a-z0-9][a-z0-9+.-]*)(?:\s+\(([^()\s]+)\))?", field)
    if not match:
        raise ValueError(f"Unrecognized Source field: {field!r}")
    return match[1], match[2] or version


def main():
    root, output = map(Path, sys.argv[1:])
    reports = [
        ("ubuntu", root / "expanded/ubuntu-native-expanded-notices.json", 94),
        ("cpython", root / "cpython/cpython-notices.json", 47),
    ]
    pins = {}
    rows = []
    for scope, path, expected in reports:
        data = json.loads(path.read_text())
        assert len(data["native_matches"]) == expected
        for row in data["native_matches"]:
            assert row["matches"]
            candidates = []
            for match in row["matches"]:
                name = match["package"]
                meta = data["packages"][name]
                assert match["version"] == meta["version"]
                assert re.fullmatch(r"[a-f0-9]{64}", meta["archive_sha256"])
                source, version = source_pin(name, meta)
                key = (source, version)
                pin = pins.setdefault(key, {"source": source, "version": version,
                                           "binary_packages": {}, "elf_paths": set()})
                pin["binary_packages"][name] = {
                    "version": meta["version"], "archive_sha256": meta["archive_sha256"],
                    "source_field": meta["source_field"],
                }
                pin["elf_paths"].add(row["path"])
                candidates.append({"source": source, "version": version, "binary_package": name,
                                   "binary_path": match["path"]})
            rows.append({"scope": scope, "path": row["path"], "sha256": row["sha256"],
                         "source_candidates": candidates, "status": "OPEN_SOURCE_ARCHIVE"})
    assert len(rows) == len({row["path"] for row in rows}) == 141
    for pin in pins.values():
        pin["elf_paths"] = sorted(pin["elf_paths"])
        pin["status"] = "OPEN_SOURCE_ARCHIVE"
        print("SOURCE", pin["source"], pin["version"], "ELF paths:", len(pin["elf_paths"]))
    output.mkdir()
    (output / "appimage-source-pins.json").write_text(json.dumps({
        "rows": rows, "source_pins": [pins[key] for key in sorted(pins)],
        "release_status": "NO-GO",
        "limits": ["Source control fields identify candidates, not verified source archives or build correspondence",
                   "Only matched Ubuntu and CPython ELF files; static runtime, Qt and non-ELF payload are separate",
                   "No source downloads, package rebuild or redistribution clearance"],
    }, indent=2, sort_keys=True) + "\n")
    print("PASS: 141 ELF occurrences;", len(pins), "exact source package candidates")


if __name__ == "__main__":
    main()
