"""Classify missing local notices without assuming redistribution clearance."""
import json
import sys
from collections import Counter
from pathlib import Path


def main():
    root, output = map(Path, sys.argv[1:])
    original = json.loads((root / "original/offline-original-notices.json").read_text())
    common = json.loads((root / "common/offline-common-license-review.json").read_text())
    provenance = json.loads((root / "provenance/offline-provenance.json").read_text())
    packages = original["packages"]
    assert len(packages) == 322
    assert len(common["links"]) == 26
    prior = {p["name"]: p for p in provenance["packages"]}
    assert set(prior) == set(packages)
    labels = Counter()
    rows = []
    for name, record in sorted(packages.items()):
        p = prior[name]
        assert p["sha256"] == record["archive_sha256"]
        assert p["declared_licenses"] == record["declared_licenses"]
        if record["notices"]:
            continue
        related = [r for r in common["links"] if r["package"] == name]
        assert len(related) == len(record["notice_links"])
        resolved = [r for r in related if r["status"] == "EXACT_NOTICE_TARGET"]
        if related and len(resolved) == len(related):
            status = "LINK_TARGETS_PRESENT_SCOPE_OPEN"
        elif related:
            status = "OPEN_NOTICE_LINKS"
        else:
            status = "OPEN_NO_LOCAL_NOTICE"
        labels.update(set(record["declared_licenses"]))
        rows.append({"package": name, "version": p["version"], "declared_licenses": record["declared_licenses"],
                     "archive_sha256": p["sha256"], "upstream_url": p["upstream_url"],
                     "depends": p["depends"], "notice_links": related, "status": status})
    assert len(rows) == 146
    counts = dict(Counter(r["status"] for r in rows))
    output.mkdir(parents=True, exist_ok=True)
    (output / "offline-missing-notice-review.json").write_text(json.dumps({
        "snapshot": provenance["snapshot"], "rows": rows, "status_counts": counts,
        "license_label_counts": dict(labels),
        "common_notice_paths": common["common_notice_files"],
        "limits": ["Declared labels are not normalized SPDX conclusions",
                   "No local notice does not establish a license violation or exemption",
                   "Upstream URLs are historical metadata, not verified source archives",
                   "Exact source notices, copyright and redistribution obligations remain OPEN"],
    }, indent=2, sort_keys=True) + "\n")
    print("PASS: reviewed 146 packages without regular local notices")
    print("Status counts:", json.dumps(counts, sort_keys=True))
    print("Distinct declared license labels:", len(labels))


if __name__ == "__main__":
    main()
