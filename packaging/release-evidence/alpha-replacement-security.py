"""Refresh scoped Alpha security evidence without installing or executing payloads."""
import datetime
import hashlib
import importlib.metadata
import json
import runpy
import sys
from pathlib import Path

from finalize_arch_artifact import verify
from review_alpha_candidate import digest, fetch, inspect, tracker
from verify_alpha_baseline import ROOT, api, require

HERE = Path(__file__).parent
HELPERS = runpy.run_path(str(HERE / "historical-security-review.py"))
SCOPE = runpy.run_path(str(HERE / "alpha-runtime-scope.py"))


def read(name):
    return json.loads((ROOT / "docs/release-evidence" / name).read_text())


def current_candidate(work, previous):
    pin = read("alpha-codex-candidate.json")
    require(pin["publication"] == "BLOCKED" and pin["previous_revision"] == previous["revision"]
            and pin["version"] == previous["version"], "Current candidate lineage mismatch")
    try:
        final = read("alpha-final-candidate.json")
    except FileNotFoundError:
        pass
    else:
        require(final["publication"] == "BLOCKED" and final["previous_revision"] == pin["revision"]
                and final["version"] == pin["version"], "Final candidate lineage mismatch")
        pin = final
    run = api(f"actions/runs/{pin['run']}")
    require(run["head_sha"] == pin["revision"] and run["status"] == "completed"
            and run["conclusion"] == "success", "Current candidate CI mismatch")
    arch = fetch(work, "current-arch", {"id": pin["artifact_id"], "sha256": pin["artifact_zip_sha256"]}, pin["run"])
    verify(arch, pin["version"], pin["revision"])
    package = arch / f"gameunfold-{pin['version']}-1-x86_64.pkg.tar.zst"
    require(digest(package) == pin["package_sha256"], "Current package digest mismatch")
    _, pkg, build, source, recipe = inspect(package, pin["revision"], pin["version"], arch / "SRCINFO")
    require(hashlib.sha256(source).hexdigest() == pin["source_sha256"]
            and hashlib.sha256(recipe).hexdigest() == pin["pkgbuild_sha256"],
            "Current source or recipe mismatch")
    return pin, pkg, build


def main(work):
    pin = read("alpha-replacement-candidate.json")
    old = read("alpha-candidate.json")
    exact = pin["exact_review"]
    require(pin["publication"] == "BLOCKED" and pin["supersedes"] == old["revision"],
            "Candidate identity mismatch")
    require(exact["dependency_declarations_equal"] and exact["buildinfo_installed_equal"]
            and not exact["dependency_input_changes"], "Historical input equivalence missing")
    run = api(f"actions/runs/{exact['run']}")
    require(run["head_sha"] == exact["revision"] and run["conclusion"] == "success"
            and run["status"] == "completed", "Exact comparison not accepted")
    review = fetch(work, "review", {"id": exact["artifact"], "sha256": exact["artifact_sha256"]}, exact["run"])
    report = json.loads((review / "replacement-review.json").read_text())
    require(report["revision"] == pin["revision"] and report["package_sha256"] == exact["package_sha256"]
            and report["buildinfo_installed_equal"] and report["dependency_declarations_equal"]
            and not report["dependency_input_changes"], "Exact report mismatch")
    require(digest(review / f"gameunfold-{pin['version']}.tar.gz") == exact["source_sha256"],
            "Source hash mismatch")
    audit = fetch(work, "python", old["artifacts"]["python"], old["runs"]["python"])
    require((audit / "source-revision.txt").read_text().strip() == old["revision"], "Python history mismatch")
    identities = []
    for line in (audit / "ci-installed.txt").read_text().splitlines():
        name, version = line.split("==", 1)
        identities.append(("PyPI", name, version))
    require(identities and len(set(identities)) == len(identities), "Invalid Python inventory")
    system_version = importlib.metadata.version("urllib3")
    identities = sorted(set(identities + [("PyPI", "urllib3", system_version)]))
    output = work / "reports"
    output.mkdir()
    current, current_pkg, current_build = current_candidate(work, pin)
    findings = list(HELPERS["osv_review"](work, "replacement-python", identities))
    require(len(findings) == len(identities), "Incomplete OSV response")
    packages = SCOPE["database"](Path("/var/lib/pacman/local"))
    scope_pin = read("alpha-runtime-scope-pin.json")
    scope = fetch(work, "scope", scope_pin, scope_pin["run"])
    historical = json.loads((scope / "runtime-scope.json").read_text())
    require(historical["revision"] == old["revision"], "Scope revision mismatch")
    observed = historical["observed_packages"]
    roots = {"depend": sorted(observed), "optdepend": []}
    # Scan current tracker against previously observed identities, not a claim of
    # a newly resolved target closure or verified CachyOS patch correspondence.
    build = {"installed": [f"{n}-{v['version']}-x86_64" for n, v in observed.items()]}
    native = tracker(output, roots, build)
    current_native = tracker(output, current_pkg, current_build,
                             feed=output / "arch-security-feed.json")
    drift = {n: {"historical": v["version"], "current": packages.get(n, {}).get("version")}
             for n, v in observed.items() if packages.get(n, {}).get("version") != v["version"]}
    fixes = read("alpha-upstream-fixes.json")
    require(fixes["revision"] == old["revision"] and len(fixes["rows"]) == 50, "Historical register mismatch")
    result = {"revision": current["revision"], "package_sha256": current["package_sha256"],
              "candidate_run": current["run"], "candidate_artifact": current["artifact_id"],
              "candidate_direct_native_tracker": current_native,
              "historical_native_scope_revision": old["revision"],
              "previous_exact_review_revision": pin["revision"],
              "queried_at_utc": datetime.datetime.now(datetime.UTC).isoformat(),
              "python_historical_revision": old["revision"], "python_osv": findings,
              "system_urllib3_observed": system_version, "native_tracker": native,
              "runner_version_drift": drift, "historical_fix_register": fixes,
              "publication": "BLOCKED",
              "open": ["CachyOS patch applicability and tracker matches",
                       "Current target runtime closure and system UMU provenance",
                       "Proton payload inventory and verification",
                       "Source acceptance and production signing"]}
    (output / "security-refresh.json").write_text(json.dumps(result, indent=2, sort_keys=True) + "\n")
    print("PYTHON IDENTITIES", len(identities), "NATIVE IDENTITIES", len(native), "DRIFT", len(drift))
    for row in findings:
        print("OSV", row["name"], row["version"], row["status"])
    require(not any(r["status"] in {"OPEN_QUERY_FAILED", "OPEN_PAGINATION"} for r in findings),
            "Incomplete OSV queries")
    print("PASS: scoped evidence refresh only; publication BLOCKED")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
