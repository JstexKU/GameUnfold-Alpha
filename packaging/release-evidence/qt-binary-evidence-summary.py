"""Reconcile historical binary evidence; never grant release or source clearance."""
import json
import sys
from collections import Counter
from pathlib import Path


def main():
    root = Path(sys.argv[1])
    index = json.loads((root / "index/qt-wheel-full-index.json").read_text())
    normalized = json.loads((root / "normalized/qt-flatpak-elf-header-normalization.json").read_text())
    assert index["release_status"] == normalized["release_status"] == "NO-GO"
    evidence = {row["path"]: row for row in normalized["rows"]}
    assert len(evidence) == len(normalized["rows"]) == 5
    rows = []
    used = set()
    for row in index["rows"]:
        status = row["binary_identity"]
        if status == "EXACT_WHEEL_BYTES":
            assert any(item["sha256"] == row["sha256"] for item in row["wheel_matches"])
        else:
            assert row["format"] == "flatpak" and len(row["basename_candidates"]) == 1
            item = evidence[row["path"]]
            assert row["path"] not in used
            used.add(row["path"])
            assert item["flatpak_sha256"] == row["sha256"]
            assert item["original_sha256"] == row["basename_candidates"][0]["sha256"]
            comparison = item["comparison"]
            result = item["normalization"]
            assert comparison["same_program_headers"]
            assert not comparison["allocated_record_differences"]
            assert not comparison["nobits_record_differences"]
            assert set(comparison["header_differences"]) <= {"shoff", "shnum", "shstr"}
            assert set(result["changed_header_offsets"]) <= set(range(40, 48)) | set(range(60, 64))
            assert result["all_load_segments_match_after_normalization"]
            assert result["all_program_segments_match_after_normalization"]
            segments = result["segments"]
            assert any(segment["type"] == 1 for segment in segments)
            assert all(segment["normalized_equal"] and segment["unexpected_difference_count"] == 0
                       for segment in segments)
            status = "PROGRAM_SEGMENTS_MATCH_HEADER_NORMALIZED"
        rows.append({"format": row["format"], "path": row["path"],
                     "sha256": row["sha256"], "binary_evidence": status,
                     "source_correspondence": "OPEN", "security_clearance": "OPEN"})
    assert used == evidence.keys()
    assert len({(row["format"], row["path"]) for row in rows}) == len(rows) == 940
    counts = Counter(row["binary_evidence"] for row in rows)
    assert counts == {"EXACT_WHEEL_BYTES": 935, "PROGRAM_SEGMENTS_MATCH_HEADER_NORMALIZED": 5}
    output = root / "reports"
    output.mkdir()
    (output / "qt-binary-evidence-summary.json").write_text(json.dumps({
        "rows": rows, "counts": dict(counts), "release_status": "NO-GO",
        "limits": ["Historical packages only; not a single-revision release candidate",
                   "Five files are not byte-identical; non-segment differences remain",
                   "No proof of exact build source, license compliance or security clearance"],
    }, indent=2, sort_keys=True) + "\n")
    print("PASS: reconciled historical Qt binary evidence", dict(counts))


if __name__ == "__main__":
    main()
