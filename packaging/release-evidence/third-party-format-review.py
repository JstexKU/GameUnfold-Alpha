"""Assess format-specific evidence coverage without asserting license applicability."""
import hashlib
import json
import sys
from pathlib import Path


def main():
    root, output = map(Path, sys.argv[1:])
    draft = json.loads((root / "draft/third-party-notice-index.json").read_text())
    native = json.loads((root / "native/native-register.json").read_text())
    assert draft["release_status"] == "NO-GO"
    index = draft["original_text_index"]
    assert len(index) == 582
    assert sum(len(v) for v in index.values()) == 1180
    for digest in index:
        path = root / "draft/original-texts" / f"{digest}.txt"
        assert hashlib.sha256(path.read_bytes()).hexdigest() == digest
    assert {p.stem for p in (root / "draft/original-texts").glob("*.txt")} == set(index)
    expected = {"deb": 235, "rpm": 235, "appimage": 376, "flatpak": 253}
    rows = {}
    for fmt, count in expected.items():
        data = native["formats"][fmt]
        assert len(data["elf"]) == count
        scope = fmt if fmt in ("appimage", "flatpak") else "appimage"
        candidates = sorted(d for d, origins in index.items() if any(
            x["scope"] == scope and (fmt not in ("deb", "rpm") or
                                    x["evidence_path"].startswith("evidence/qt/"))
            for x in origins))
        rows[fmt] = {"revision": data["source_revision"], "elf_occurrences": count,
                     "historical_payload_notice_candidates": data["notice_candidates"],
                     "candidate_original_text_digests": candidates,
                     "external_or_unresolved_names": data["external_or_unresolved"],
                     "status": "OPEN_APPLICABILITY_AND_SOURCE"}
    offline = draft["formats"]["offline"]
    rows["arch"] = {"direct_components": offline["arch_direct_components"],
                    "status": "OPEN_EXTERNAL_SYSTEM_SCOPE_AND_OWNER_LICENSE"}
    rows["offline"] = {"packages": offline["packages"], "elf_occurrences": offline["elf_occurrences"],
                       "candidate_original_text_digests": sorted(d for d, origins in index.items()
                           if any(x["scope"] == "offline" for x in origins)),
                       "packages_without_regular_notices": offline["packages_without_regular_notices"],
                       "status": "OPEN_APPLICABILITY_AND_SOURCE"}
    assert not rows["deb"]["historical_payload_notice_candidates"]
    assert not rows["rpm"]["historical_payload_notice_candidates"]
    assert rows["offline"]["packages"] == 322
    output.mkdir(parents=True, exist_ok=True)
    (output / "third-party-format-coverage.json").write_text(json.dumps({
        "release_status": "NO-GO", "formats": rows,
        "limits": ["Candidate texts are not an approved per-format license selection",
                   "Historical payload notice candidates are filename-based, not complete coverage",
                   "Different source revisions; final package must be independently reviewed",
                   "Owner license, corresponding source and security gates remain open"],
    }, indent=2, sort_keys=True) + "\n")
    lines = ["# Third-party notice coverage — private audit", "", "NO-GO for distribution.", "",
             "| Format | Candidate texts | Status |", "| --- | ---: | --- |"]
    for fmt, row in rows.items():
        count = len(row["candidate_original_text_digests"]) if "candidate_original_text_digests" in row else "not assigned"
        lines.append(f"| {fmt} | {count} | {row['status']} |")
        print("Format:", fmt, "candidate texts:", count)
    (output / "FORMAT_COVERAGE.md").write_text("\n".join(lines) + "\n")
    print("PASS: six historical format scopes and 582 original text digests reviewed")
    print("NO-GO: applicable notices and source obligations remain open")


if __name__ == "__main__":
    main()
