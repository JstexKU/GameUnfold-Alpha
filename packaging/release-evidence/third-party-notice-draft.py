"""Produce a private third-party notice draft with digest-deduplicated original texts."""
import hashlib
import json
import sys
from pathlib import Path


def main():
    root, output = map(Path, sys.argv[1:])
    output.mkdir(parents=True, exist_ok=True)
    records = {}
    summaries = {}
    for scope in ("appimage", "flatpak", "offline"):
        base = root / scope
        summary = json.loads((base / f"{scope}-license-evidence.json").read_text())
        assert summary["release_status"] == "NO-GO"
        summaries[scope] = summary
        index = json.loads((base / "evidence-index.json").read_text())
        for relative, expected in sorted(index.items()):
            rel = Path(relative)
            assert not rel.is_absolute() and ".." not in rel.parts
            if "original-notices" not in rel.parts:
                continue
            src = base / rel
            assert src.is_file() and not src.is_symlink()
            raw = src.read_bytes()
            assert hashlib.sha256(raw).hexdigest() == expected
            if expected not in records:
                dest = output / "original-texts" / f"{expected}.txt"
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_bytes(raw)
                records[expected] = []
            records[expected].append({"scope": scope, "evidence_path": relative})
    assert records
    qt = json.loads((root / "appimage/evidence/qt/qt-source-obligations.json").read_text())
    qt_formats = {}
    for row in qt["binary_source_candidates"]:
        fmt = row["format"]
        qt_formats[fmt] = qt_formats.get(fmt, 0) + 1
    assert qt_formats == {"deb": 235, "rpm": 235, "appimage": 235, "flatpak": 235}
    report = {"release_status": "NO-GO", "scope": "PRIVATE DRAFT, NOT FOR DISTRIBUTION",
              "distinct_original_texts": len(records),
              "evidence_occurrences": sum(len(v) for v in records.values()),
              "qt_format_counts": qt_formats, "formats": summaries,
              "original_text_index": records,
              "open": ["Determine actual applicable notices per format and final candidate revision",
                       "DEB/RPM lack shipped notice candidates; Qt corresponding source remains OPEN",
                       "Resolve owner license and contributor/asset rights",
                       "Resolve security gate, source delivery, signing and physical acceptance"]}
    (output / "third-party-notice-index.json").write_text(json.dumps(report, indent=2, sort_keys=True) + "\n")
    lines = ["# THIRD_PARTY_NOTICES — PRIVATE AUDIT DRAFT", "",
             "NOT FOR DISTRIBUTION. This is not a complete license notice set or source offer.", "",
             "Historical artifacts span different revisions. The original texts are unchanged;",
             "identical bytes are stored once, with every origin in third-party-notice-index.json.", "",
             "## Scope", "", "- DEB/RPM: Qt source evidence; shipped notices and exact applicability OPEN.",
             "- AppImage: Qt, Runtime, Ubuntu libraries, CPython.",
             "- Flatpak: Qt, UMU, Kerberos, Python wheels and external runtime.",
             "- Arch/Offline: system dependencies and historical snapshot packages.", "",
             "## Open release gates", ""]
    lines.extend("- " + item for item in report["open"])
    for scope, summary in summaries.items():
        lines.extend(["", f"## {scope} — unresolved obligations", ""])
        lines.extend("- " + item for item in summary["open"])
    (output / "THIRD_PARTY_NOTICES.draft.md").write_text("\n".join(lines) + "\n")
    print("PASS: consolidated private notice draft")
    print("Distinct original texts:", len(records))
    print("Evidence occurrences:", report["evidence_occurrences"])
    print("NO-GO: release obligations remain open")


if __name__ == "__main__":
    main()
