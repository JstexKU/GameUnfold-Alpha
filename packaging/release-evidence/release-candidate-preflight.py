"""Report historical release blockers; refuse promotion of historical evidence."""
import json
import subprocess
import sys
from pathlib import Path

FORMATS = ("arch", "deb", "rpm", "appimage", "flatpak", "offline")
ROOT = Path(__file__).resolve().parents[2]


def require(condition, message):
    if not condition:
        raise ValueError(message)


def read(path):
    return json.loads(path.read_text())


def report(root):
    data = {}
    for scope in ("ubuntu", "umu", "arch"):
        item = read(root / "input" / scope / "security-remediation-candidates.json")
        require(item["scope"] == scope and item["release_status"] == "NO-GO",
                f"Unexpected evidence scope: {scope}")
        data[scope] = item["rows"]
    ubuntu = data["ubuntu"]
    require(len(ubuntu) == len({row["name"] for row in ubuntu}) == 19, "Ubuntu scope")
    newer = [r for r in ubuntu if r["relation"] == "newer"]
    require(len(newer) == 4 and all(r["status"] == "OPEN_NEWER_CANDIDATE_ADVISORIES_FOUND"
                                   for r in newer), "Ubuntu update evidence changed")
    require(sum(r["status"] == "OPEN_NO_NEWER_INDEXED_VERSION" for r in ubuntu) == 15,
            "Ubuntu residual evidence changed")
    require(len(data["umu"]) == 1 and data["umu"][0]["status"] == "OPEN_UPSTREAM_UMU_REVIEW",
            "UMU evidence changed")
    require(len(data["arch"]) == 25 and all(r["status"] == "OPEN_NO_FIXED_VERSION_REVIEW"
                                         for r in data["arch"]), "Arch residual evidence changed")
    owner = read(ROOT / "docs/release-evidence/owner-rights-confirmations.json")
    require(owner["release_authorization"] == "OPEN", "Owner release record changed")
    require(owner["statements"]["contribution_distribution_rights"]["status"] == "OWNER_CONFIRMED",
            "Missing owner code statement")
    common = ["candidate_revision_and_payload_not_selected", "candidate_security_inventory_open",
              "exact_notice_and_corresponding_source_open", "production_signing_open",
              "physical_candidate_acceptance_open", "owner_release_authorization_open"]
    qt = "embedded_qt_patch_and_source_gate_open"
    blockers = {
        "arch": ["native_host_dependency_review_open"],
        "deb": [qt, "system_dependency_review_open"],
        "rpm": [qt, "system_dependency_review_open"],
        "appimage": [qt, "ubuntu_19_package_review_open", "two_historical_source_sets_open",
                     "static_runtime_source_and_security_open"],
        "flatpak": [qt, "umu_bundled_urllib3_review_open", "wheel_and_kerberos_source_review_open",
                    "external_runtime_review_open"],
        "offline": ["arch_25_tracker_records_open", "upstream_lock_signing_and_local_assembly_open",
                    "distribution_strategy_owner_approval_open"],
    }
    result = {
        "schema": 1, "scope": "historical evidence only",
        "review_revision": subprocess.check_output(
            ["git", "-C", str(ROOT), "rev-parse", "HEAD"], text=True).strip(),
        "candidate_revision": None, "release_status": "NO-GO",
        "security_summary": {"ubuntu": {"packages": 19, "newer_still_matched": 4,
                                       "no_newer_indexed": 15, "rows": ubuntu},
                             "umu": data["umu"], "arch": data["arch"]},
        "formats": {name: {"status": "BLOCKED", "blockers": common + blockers[name]}
                    for name in FORMATS},
        "owner_statements": owner,
        "limits": ["Historical evidence cannot authorize a new candidate",
                   "Diagnostic CI success is not a security or compliance decision",
                   "Refusal check is a standalone development guard, not wired to publishing",
                   "Private development builds are unaffected"],
    }
    (root / "reports/candidate-preflight.json").write_text(
        json.dumps(result, indent=2, sort_keys=True) + "\n")
    print("PASS: reconciled historical security blockers; 6/6 formats NO-GO")


def main():
    mode, location, *args = sys.argv[1:]
    root = Path(location)
    if mode == "report":
        require(not args, "Unexpected arguments")
        report(root)
    elif mode == "check":
        require(len(args) == 1 and args[0] in FORMATS, "Unknown format")
        # This historical-only preflight cannot grant production approval,
        # even if a locally edited report claims PASS.
        print("BLOCKED: historical evidence cannot authorize", args[0])
        raise SystemExit(3)
    else:
        raise ValueError("Unknown mode")


if __name__ == "__main__":
    main()
