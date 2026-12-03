"""Close the historical license evidence audit with explicit unresolved release gates."""
import hashlib
import json
import runpy
import subprocess
import sys
from pathlib import Path


def main():
    root, output = map(Path, sys.argv[1:])
    repo = Path(__file__).resolve().parents[2]
    helpers = repo / "packaging/release-evidence"
    runpy.run_path(str(helpers / "license-metadata-review.py"))["main"]()
    draft = json.loads((root / "draft/third-party-notice-index.json").read_text())
    coverage = json.loads((root / "coverage/third-party-format-coverage.json").read_text())
    security = json.loads((root / "security/qt-advisory.json").read_text())
    assert draft["release_status"] == coverage["release_status"] == "NO-GO"
    assert draft["distinct_original_texts"] == 582 and draft["evidence_occurrences"] == 1180
    assert set(coverage["formats"]) == {"deb", "rpm", "appimage", "flatpak", "arch", "offline"}
    assert security["status"] == "BLOCKED_PATCH_NOT_VERIFIED"
    assert security["embedded_qt"] == "6.12.0"
    assert security["advisory"] == "CVE-2026-116337"
    for digest in draft["original_text_index"]:
        assert hashlib.sha256((root / "draft/original-texts" / f"{digest}.txt").read_bytes()).hexdigest() == digest
    gates = {
        "owner_code_license": {"status": "PASS", "evidence": "GPL-3.0-only; owner choice recorded"},
        "third_party_applicability": {"status": "OPEN", "evidence": "582 original text candidates, not approved per-format notices"},
        "corresponding_source": {"status": "OPEN", "evidence": "Exact source, patches, replacement/relink and delivery obligations unresolved"},
        "resource_and_contributor_rights": {"status": "OPEN", "evidence": "Resource hashes and Git author counts do not prove rights"},
        "security": {"status": "BLOCKED", "evidence": security},
        "native_advisory_review": {"status": "OPEN", "evidence": "Historical ELF inventories not full native vulnerability clearance"},
        "candidate_provenance": {"status": "OPEN", "evidence": "Historical evidence spans different revisions"},
        "signing": {"status": "OPEN", "evidence": "No owner-approved production signing identity"},
        "physical_acceptance": {"status": "OPEN", "evidence": "Fixture CI not hardware or arbitrary game certification"},
        "release_authorization": {"status": "OPEN", "evidence": "No explicit authorization for public binary release"},
    }
    revision = subprocess.check_output(["git", "-C", str(repo), "rev-parse", "HEAD"], text=True).strip()
    report = {"audit_status": "EVIDENCE_REVIEW_COMPLETE", "release_status": "NO-GO",
              "audit_revision": revision, "candidate_revision": None, "gates": gates,
              "notice_texts": 582, "notice_origins": 1180,
              "format_status": {k: v["status"] for k, v in coverage["formats"].items()},
              "limits": ["Historical evidence only; not a new advisory scan",
                         "Audit completion is not legal or security clearance",
                         "No release, tag, merge, production signing or package rebuild"]}
    output.mkdir(parents=True, exist_ok=True)
    (output / "final-license-audit.json").write_text(json.dumps(report, indent=2, sort_keys=True) + "\n")
    lines = ["# GU-040.06d final license audit", "", "Audit evidence reviewed; public binary release: NO-GO.", "",
             "| Gate | Status |", "| --- | --- |"]
    lines.extend(f"| {name} | {gate['status']} |" for name, gate in gates.items())
    (output / "FINAL_LICENSE_AUDIT.md").write_text("\n".join(lines) + "\n")
    print("PASS: final historical license evidence audit")
    print("Release decision: NO-GO")
    print("Unresolved gates:", sum(v["status"] != "PASS" for v in gates.values()))


if __name__ == "__main__":
    main()
