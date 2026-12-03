"""Expand historical advisory matches; preserve uncertainty and release blockers."""
import concurrent.futures
import json
import re
import subprocess
import sys
from pathlib import Path

EXPECTED = {"ubuntu": (71, 19), "python": (10, 1), "arch": (322, 79)}
VERSION = re.compile(r"[A-Za-z0-9][A-Za-z0-9:._+~\-]*")
IDENTIFIER = re.compile(r"[A-Za-z0-9][A-Za-z0-9._\-]{0,127}")


def read(path):
    return json.loads(path.read_text())


def write(path, data):
    path.write_text(json.dumps(data, indent=2, sort_keys=True) + "\n")


def get_detail(output, identifier):
    assert IDENTIFIER.fullmatch(identifier), identifier
    path = output / f"{identifier}.json"
    command = ["curl", "--fail", "--location", "--proto", "=https",
               "--proto-redir", "=https", "--connect-timeout", "10",
               "--max-time", "35", "--retry", "1", "--max-filesize", str(4 * 1024 * 1024),
               "--silent", "--show-error", "--output", str(path),
               f"https://api.osv.dev/v1/vulns/{identifier}"]
    try:
        subprocess.run(command, check=True, timeout=85)
        data = read(path)
        assert data["id"] == identifier and isinstance(data.get("affected"), list)
        return identifier, data, None
    except (subprocess.SubprocessError, OSError, ValueError, KeyError, AssertionError) as exc:
        path.unlink(missing_ok=True)
        return identifier, None, str(exc)


def osv_triage(output, rows):
    ids = sorted({v["id"] for r in rows for v in r.get("advisories", [])})
    assert len(ids) <= 500, "Advisory limit exceeded; split review explicitly"
    details_dir = output / "osv-details"
    details_dir.mkdir()
    details, errors = {}, {}
    with concurrent.futures.ThreadPoolExecutor(max_workers=5) as pool:
        for identifier, data, error in pool.map(lambda i: get_detail(details_dir, i), ids):
            if error is None:
                details[identifier] = data
            else:
                errors[identifier] = error
    result = []
    for row in rows:
        for advisory in row["advisories"]:
            identifier = advisory["id"]
            record = {"name": row["name"], "version": row["version"],
                      "ecosystem": row["ecosystem"], "id": identifier}
            data = details.get(identifier)
            if data is None:
                record.update(status="OPEN_DETAIL_UNAVAILABLE", error=errors[identifier])
            else:
                affected = [a for a in data["affected"]
                            if a.get("package", {}).get("ecosystem") == row["ecosystem"]
                            and a.get("package", {}).get("name", "").lower().replace("_", "-")
                            == row["name"].lower().replace("_", "-")]
                record.update(
                    modified=data.get("modified"), withdrawn=data.get("withdrawn"),
                    aliases=data.get("aliases", []), severity=data.get("severity", []),
                    summary=data.get("summary"), affected=affected,
                    fixed_candidates=sorted({event["fixed"] for a in affected
                                             for r in a.get("ranges", [])
                                             if r.get("type") != "GIT"
                                             for event in r.get("events", []) if "fixed" in event}),
                    status="OPEN_WITHDRAWN_RECORD_REVIEW" if data.get("withdrawn") else
                    ("ADVISORY_VERSION_MATCH_REVIEW" if affected else "OPEN_PACKAGE_MAPPING"),
                )
            result.append(record)
            print(record["status"], record["name"], identifier, flush=True)
    return result, errors


def compare(left, right):
    assert VERSION.fullmatch(left) and VERSION.fullmatch(right)
    value = int(subprocess.check_output(["vercmp", left, right], text=True).strip())
    assert value in (-1, 0, 1)
    return value


def arch_triage(rows):
    assert compare("1:1.0-1", "2.0-1") == 1
    assert compare("1.0-2", "1.0-1") == 1
    assert compare("1.0-1", "1.0-1") == 0
    results = []
    for row in rows:
        for group in row["tracker_groups"]:
            affected, fixed = group.get("affected"), group.get("fixed")
            record = {"name": row["name"], "version": row["version"],
                      "group": group.get("name"), "issues": group.get("issues", []),
                      "severity": group.get("severity"), "tracker_status": group.get("status"),
                      "affected": affected, "fixed": fixed}
            status = "OPEN_VERSION_METADATA"
            if isinstance(fixed, str) and VERSION.fullmatch(fixed):
                status = ("AT_OR_ABOVE_TRACKER_FIXED" if compare(row["version"], fixed) >= 0
                          else "BELOW_TRACKER_FIXED_REVIEW")
            elif isinstance(affected, str) and VERSION.fullmatch(affected):
                status = "OPEN_NO_FIXED_VERSION_REVIEW"
            record["status"] = status
            results.append(record)
            if status != "AT_OR_ABOVE_TRACKER_FIXED":
                print(status, row["name"], row["version"], record["group"], flush=True)
    return results


def main():
    directory, scope = sys.argv[1:]
    root = Path(directory)
    source = read(root / "input/security-review.json")
    rows = source["rows"]
    assert source["scope"] == scope and len(rows) == EXPECTED[scope][0]
    output = root / "reports"
    if scope == "arch":
        matches = [r for r in rows if r["status"] == "OPEN_VERSION_RANGE_REVIEW"]
        assert len(matches) == EXPECTED[scope][1]
        result = arch_triage(matches)
        errors = {}
    else:
        matches = [r for r in rows if r["status"] == "ADVISORIES_FOUND"]
        assert len(matches) == EXPECTED[scope][1]
        result, errors = osv_triage(output, matches)
    assert result
    counts = {}
    for row in result:
        status = row["status"]
        counts[status] = counts.get(status, 0) + 1
    write(output / "advisory-triage.json", {
        "scope": scope, "historical_query_timestamp": source["queried_at_utc"],
        "queried_packages": len(rows), "matched_packages": len(matches),
        "records": result, "counts": counts, "detail_errors": errors,
        "release_status": "NO-GO",
        "limits": [
            "OSV exact-version query matches require advisory, distro patch and payload review",
            "Fixed versions are candidates, not an instruction to install or change dependencies",
            "Arch at-or-above fixed is a per-tracker-version comparison, not full security clearance",
            "No-match records, external components, static runtime and Qt native gates remain separate",
        ],
    })
    print("TRIAGE", scope, len(result), json.dumps(counts, sort_keys=True))
    assert not errors, "Incomplete OSV advisory detail collection"


if __name__ == "__main__":
    main()
