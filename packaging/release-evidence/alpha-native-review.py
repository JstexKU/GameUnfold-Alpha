"""Review the exact candidate build environment, not a claimed runtime closure."""
import json
import re
import sys
import tarfile
from pathlib import Path

from review_alpha_candidate import command, digest, fetch, fields
from verify_alpha_baseline import ROOT, require


def main(work):
    pin = json.loads((ROOT / "docs/release-evidence/alpha-candidate.json").read_text())
    review_pin = json.loads((ROOT / "docs/release-evidence/alpha-review-pin.json").read_text())
    arch = fetch(work, "arch", pin["artifacts"]["arch"], pin["runs"]["arch"])
    reviewed = fetch(work, "review", review_pin, review_pin["run"])
    report = json.loads((reviewed / "candidate-review.json").read_text())
    package = arch / f"gameunfold-{pin['version']}-1-x86_64.pkg.tar.zst"
    require(report["revision"] == pin["revision"] and digest(package) == report["package_sha256"],
            "Candidate identity mismatch")
    with tarfile.open(package, "r|zst") as archive:
        for member in archive:
            if member.name == ".BUILDINFO":
                require(member.isfile() and member.size < 1024**2, "Invalid BUILDINFO")
                with archive.extractfile(member) as handle:
                    installed = fields(handle.read())["installed"]
                break
        else:
            raise ValueError("Missing BUILDINFO")
    feed = json.loads((reviewed / "arch-security-feed.json").read_text())
    require(isinstance(feed, list) and feed, "Missing tracker evidence")
    groups = {}
    for group in feed:
        for name in group["packages"]:
            groups.setdefault(name, []).append(group)
    rows = {}
    for entry in installed:
        match = re.fullmatch(r"(.+)-([^-]+)-([^-]+)-([^-]+)", entry)
        require(match is not None, f"Invalid installed identity: {entry}")
        name, version, release, architecture = match.groups()
        require(name not in rows, f"Duplicate build package: {name}")
        version += "-" + release
        matches = []
        for group in groups.get(name, []):
            fixed = group.get("fixed")
            status = "OPEN_NO_FIXED_OR_BACKPORT_REVIEW"
            if isinstance(fixed, str) and re.fullmatch(r"[0-9A-Za-z:._+~\-]+", fixed):
                status = ("AT_OR_ABOVE_TRACKER_FIXED"
                          if int(command("vercmp", version, fixed).strip()) >= 0
                          else "OPEN_BELOW_FIXED")
            matches.append({"group": group.get("name"), "fixed": fixed,
                            "issues": group.get("issues", []), "status": status})
            if status.startswith("OPEN"):
                print("OPEN", name, version, group.get("name"), fixed, flush=True)
        rows[name] = {"version": version, "architecture": architecture, "advisories": matches}
    require(len(rows) >= 15, "Incomplete build environment")
    output = work / "reports"
    output.mkdir()
    findings = [m for row in rows.values() for m in row["advisories"]]
    result = {"revision": pin["revision"], "package_sha256": report["package_sha256"],
              "tracker_timestamp": report["queried_at_utc"], "packages": rows,
              "counts": {"build_packages": len(rows), "tracker_records": len(findings),
                         "open_records": sum(m["status"].startswith("OPEN") for m in findings)},
              "publication": "BLOCKED",
              "limits": ["BUILDINFO includes build-only and unrelated environment packages",
                         "Not an installed target runtime closure or CachyOS patch verification",
                         "No tracker match is not clearance; external UMU/Proton and target runtime remain open"]}
    (output / "native-build-review.json").write_text(json.dumps(result, indent=2, sort_keys=True) + "\n")
    print("BUILD ENVIRONMENT", json.dumps(result["counts"], sort_keys=True), flush=True)


if __name__ == "__main__":
    main(Path(sys.argv[1]))
