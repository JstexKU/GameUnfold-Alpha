"""Compare exact historical Qt ELF hashes against previously verified wheel evidence."""
import json
import re
import sys
from pathlib import Path


def main():
    root, output = map(Path, sys.argv[1:])
    qt = json.loads((root / "qt/qt-source-obligations.json").read_text())
    wheels = json.loads((root / "wheels/flatpak-wheel-notices.json").read_text())
    native = json.loads((root / "native/native-register.json").read_text())
    expected = {
        "PySide6-Essentials": "16f4b5e41daf49235ae048458243da9efe5f3d8040f9cc5aa454ce69893d3bd9",
        "shiboken6": "3bde565bb0890044b5c7f63808adddede5abc241e9395a2bfed61919884d6240",
    }
    for name, digest in expected.items():
        assert wheels["wheels"][name]["archive_sha256"] == digest
    index = {}
    flatpak = native["formats"]["flatpak"]["elf"]
    for row in wheels["native_matches"]:
        assert flatpak[row["path"]]["sha256"] == row["sha256"]
        matches = [m for m in row["wheel_matches"] if m["wheel"] in expected]
        if matches:
            index.setdefault(row["sha256"], set()).update(
                (m["wheel"], m["path"]) for m in matches)
    assert index
    rows = []
    counts = {}
    seen = set()
    for row in qt["binary_source_candidates"]:
        fmt, path, digest = row["format"], row["path"], row["sha256"]
        assert (fmt, path) not in seen
        seen.add((fmt, path))
        assert re.fullmatch(r"[a-f0-9]{64}", digest)
        assert native["formats"][fmt]["elf"][path]["sha256"] == digest
        matches = [{"wheel": name, "path": member} for name, member in sorted(index.get(digest, ()))]
        state = "EXACT_WHEEL_BYTES" if matches else "OPEN_NO_MATCH_IN_RETAINED_INDEX"
        rows.append({**row, "wheel_matches": matches, "binary_identity": state,
                     "corresponding_source": "OPEN"})
        totals = counts.setdefault(fmt, {"exact": 0, "open": 0})
        totals["exact" if matches else "open"] += 1
    assert len(rows) == 940
    assert set(counts) == {"deb", "rpm", "appimage", "flatpak"}
    assert all(sum(c.values()) == 235 for c in counts.values())
    output.mkdir(parents=True, exist_ok=True)
    (output / "qt-binary-correspondence.json").write_text(json.dumps({
        "wheel_archive_sha256": expected, "counts": counts, "rows": rows,
        "release_status": "NO-GO",
        "limits": ["Index restricted to previously verified wheel members matching historical Flatpak ELF bytes",
                   "Unmatched rows are not proof of modification or absence from upstream wheels",
                   "Historical revisions differ; no current candidate verified",
                   "Exact wheel bytes do not prove build-source correspondence or security remediation"],
    }, indent=2, sort_keys=True) + "\n")
    for fmt, totals in sorted(counts.items()):
        print(fmt, "exact:", totals["exact"], "open:", totals["open"])
    print("PASS: 940 historical Qt ELF occurrences reconciled")
    print("NO-GO: corresponding source and security remain open")


if __name__ == "__main__":
    main()
