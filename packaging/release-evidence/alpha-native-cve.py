"""Collect authoritative CVE records for unresolved observed native dependencies."""
import concurrent.futures
import json
import os
import re
import subprocess
import sys
import time
import urllib.request
import zipfile
from pathlib import Path

from review_alpha_candidate import digest, fetch
from verify_alpha_baseline import ROOT, api, require


def fetch_partial(work, name, pin, run_id):
    artifact = api(f"actions/artifacts/{pin['id']}")
    require(not artifact["expired"] and artifact["workflow_run"]["id"] == run_id,
            "Unexpected artifact identity")
    require(artifact["digest"] == "sha256:" + pin["sha256"], "Unexpected API digest")
    require(0 < artifact["size_in_bytes"] <= 20 * 1024**2, "Unexpected artifact size")
    archive = work / f"{name}.zip"
    with archive.open("xb") as handle:
        subprocess.run(["gh", "api",
                        f"repos/{os.environ['GITHUB_REPOSITORY']}/actions/artifacts/{pin['id']}/zip"],
                       stdout=handle, timeout=180, check=True)
    require(digest(archive) == pin["sha256"], "Artifact bytes mismatch")
    output = work / name
    output.mkdir()
    with zipfile.ZipFile(archive) as source:
        entries = source.infolist()
        require(len(entries) <= (100 if name == "partial" else 40)
                and sum(i.file_size for i in entries) <= 30 * 1024**2,
                "Unexpected ZIP size")
        for item in entries:
            require(item.filename == Path(item.filename).name and not item.is_dir()
                    and item.filename not in {"", ".", ".."}, "Unexpected ZIP member")
            with (output / item.filename).open("xb") as handle:
                handle.write(source.read(item))
    return output



def retrieve(identifier):
    require(re.fullmatch(r"CVE-[0-9]{4}-[0-9]{4,}", identifier), "Invalid CVE")
    year, number = identifier.split("-")[1:]
    bucket = number[:-3] + "xxx"
    urls = [
        "https://cveawg.mitre.org/api/cve/" + identifier,
        f"https://raw.githubusercontent.com/CVEProject/cvelistV5/main/cves/{year}/{bucket}/{identifier}.json",
    ]
    errors = []
    for url in urls:
        for attempt in range(2):
            try:
                request = urllib.request.Request(url, headers={"User-Agent": "GameUnfold-security-review"})
                with urllib.request.urlopen(request, timeout=25) as response:
                    raw = response.read(2 * 1024**2 + 1)
                require(len(raw) <= 2 * 1024**2, "CVE response too large")
                data = json.loads(raw)
                require(data["cveMetadata"]["cveId"] == identifier, "CVE identity mismatch")
                require(data["cveMetadata"]["state"] in {"PUBLISHED", "REJECTED"}, "Unpublished CVE")
                return identifier, data, None
            except (OSError, ValueError, KeyError) as error:
                errors.append(f"{url}: {error}")
                if attempt == 0:
                    time.sleep(2)
    return identifier, None, "; ".join(errors)


def main(work):
    pin = json.loads((ROOT / "docs/release-evidence/alpha-runtime-scope-pin.json").read_text())
    source = fetch(work, "scope", pin, pin["run"])
    report = json.loads((source / "runtime-scope.json").read_text())
    candidate = json.loads((ROOT / "docs/release-evidence/alpha-candidate.json").read_text())
    require(report["revision"] == candidate["revision"], "Candidate revision mismatch")
    rows = [r for r in report["open_records"] if r["scope"] != "outside-observed-closure"]
    require(len(rows) == 27 and not report["version_mismatches"] and not report["required_missing"],
            "Unexpected scope; review changed evidence")
    identifiers = sorted({i for row in rows for i in row["issues"]})
    require(0 < len(identifiers) <= 100, "Unexpected CVE count")
    output = work / "reports"
    output.mkdir()
    details = {}
    errors = {}
    partial_pin = json.loads((ROOT / "docs/release-evidence/alpha-cve-partial-pin.json").read_text())
    partial = fetch_partial(work, "partial", partial_pin, partial_pin["run"])
    previous = json.loads((partial / "native-cve-review.json").read_text())
    require(previous["revision"] == report["revision"]
            and previous["package_sha256"] == report["package_sha256"], "Partial identity mismatch")
    missing = sorted(previous["errors"])
    require(set(missing) == {"CVE-2025-5278", "CVE-2025-49794", "CVE-2025-6020"},
            "Unexpected partial errors")
    require(previous["distinct_cves"] == len(identifiers) == 46 and previous["retrieved"] == 43,
            "Unexpected partial counts")
    saved = {}
    for identifier in identifiers:
        if identifier in missing:
            continue
        data = json.loads((partial / (identifier + ".json")).read_text())
        require(data["cveMetadata"]["cveId"] == identifier, "Cached CVE identity mismatch")
        saved[identifier] = (identifier, data, None)
    print("REUSED", len(saved), "FETCHING", len(missing), flush=True)
    with concurrent.futures.ThreadPoolExecutor(max_workers=3) as pool:
        fetched = list(pool.map(retrieve, missing))
    for identifier, data, error in [*saved.values(), *fetched]:
        if error is not None:
            errors[identifier] = error
            continue
        (output / (identifier + ".json")).write_text(json.dumps(data, sort_keys=True) + "\n")
        cna = data.get("containers", {}).get("cna", {})
        details[identifier] = {
            "state": data["cveMetadata"].get("state"),
            "affected": cna.get("affected", []),
            "references": cna.get("references", []),
            "descriptions": cna.get("descriptions", []),
        }
    results = []
    for row in rows:
        for identifier in row["issues"]:
            detail = details.get(identifier)
            state = "OPEN_AUTHORITATIVE_RANGE_REVIEW"
            if detail is None:
                state = "OPEN_RECORD_UNAVAILABLE"
            elif detail["state"] == "REJECTED":
                state = "REJECTED_CVE_RECORD_REVIEW"
            results.append({**row, "cve": identifier, "review_status": state,
                            "authoritative": detail})
            print("REVIEW", row["name"], row["observed_version"], identifier, state, flush=True)
    (output / "native-cve-review.json").write_text(json.dumps({
        "revision": report["revision"], "package_sha256": report["package_sha256"],
        "sources": ["https://cveawg.mitre.org/api/cve/", "https://github.com/CVEProject/cvelistV5"], "rows": results,
        "distinct_cves": len(identifiers), "retrieved": len(details), "errors": errors,
        "publication": "BLOCKED",
        "limits": ["CNA version ranges and references require upstream fix applicability review",
                   "Do not equate distro version with upstream version automatically",
                   "No automatic clearance or host updates"]}, indent=2, sort_keys=True) + "\n")
    print("CVE RECORDS", len(identifiers), "RETRIEVED", len(details), "ERRORS", len(errors), flush=True)
    for identifier, error in errors.items():
        print("FETCH ERROR", identifier, error, flush=True)
    require(not errors, "Incomplete authoritative records; retained partial report")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
