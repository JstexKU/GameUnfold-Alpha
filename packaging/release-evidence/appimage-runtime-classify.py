"""Classify AppImage runtime differences using verified section evidence."""
import json
import sys
from pathlib import Path


def main():
    source, output = map(Path, sys.argv[1:])
    data = json.loads(source.read_text())
    assert data["upstream_bytes"] == data["embedded_bytes"] == 944632
    assert data["different_overlapping_bytes"] == 16
    assert data["size_delta"] == 0
    difference, = data["difference_ranges"]
    start, end = difference["start"], difference["end_exclusive"]
    assert end - start == 16
    sections = [s for s in data["embedded_sections"] if s["type"] != 8
                and s["offset"] < end and start < s["offset"] + s["size"]]
    executable = [s["name"] for s in sections if s["flags"] & 4]
    same_layout = data["upstream_sections"] == data["embedded_sections"]
    result = {
        "difference": difference, "intersecting_sections": sections,
        "executable_section_intersections": executable, "same_section_layout": same_layout,
        "status": "OPEN_TRANSFORMATION_SOURCE_REVIEW",
        "limits": ["Section intersection is not a program-header or code-integrity proof",
                   "Exact appimagetool transformation source and input/output bytes require review",
                   "No license or security clearance"],
    }
    output.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n")
    print("PASS: classified 16-byte runtime difference")
    print("Difference offset:", start, end)
    print("Section names:", json.dumps(difference["sections"]))
    print("Executable section intersections:", json.dumps(executable))
    print("Same section layout:", same_layout)


if __name__ == "__main__":
    main()
