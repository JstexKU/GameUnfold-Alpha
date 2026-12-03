"""Distinguish distro UMU from managed zipapp and preserve exact advisory evidence."""
import json
import re
import runpy
import subprocess
import sys
import zipfile
from email.parser import Parser
from pathlib import Path

from review_alpha_candidate import fetch
from verify_alpha_baseline import ROOT, require

HELPERS = runpy.run_path(str(Path(__file__).with_name("historical-security-review.py")))


def query(*args):
    return subprocess.check_output(["pacman", *args], text=True, timeout=30)


def main(work):
    pin = json.loads((ROOT / "docs/release-evidence/alpha-external-runtime-pin.json").read_text())
    source = fetch(work, "external", pin, pin["run"])
    report = json.loads((source / "external-runtime-review.json").read_text())
    candidate = json.loads((ROOT / "docs/release-evidence/alpha-candidate.json").read_text())
    require(report["revision"] == candidate["revision"], "Runtime evidence revision mismatch")
    managed, = report["providers"]["umu"]
    require(managed["tag"] == "1.4.4" and managed["distributions"]["urllib3"]["version"] == "2.7.0",
            "Managed runtime changed")
    output = work / "reports"
    output.mkdir()
    observed = {}
    files = query("-Qlq", "umu-launcher").splitlines()
    require(files, "System UMU inventory missing")
    for package in ("umu-launcher", "python-urllib3"):
        result = subprocess.run(["pacman", "-Q", package], capture_output=True,
                                text=True, check=False, timeout=15)
        observed[package] = {"identity": result.stdout.strip(), "available": result.returncode == 0}
    embedded = []
    for name in files:
        path = Path(name)
        if path.name not in {"umu-run", "umu_run.py"} or not path.is_file():
            continue
        if path.stat().st_size > 16 * 1024**2:
            continue
        if zipfile.is_zipfile(path):
            with zipfile.ZipFile(path) as archive:
                for item in archive.infolist():
                    if re.fullmatch(r"urllib3-[^/]+\.dist-info/METADATA", item.filename):
                        require(item.file_size <= 1024**2, "Oversized metadata")
                        meta = Parser().parsestr(archive.read(item).decode())
                        embedded.append({"path": name, "version": meta["Version"]})
    distro_metadata = []
    if observed["python-urllib3"]["available"]:
        for name in query("-Qlq", "python-urllib3").splitlines():
            if re.search(r"/urllib3-[^/]+\.dist-info/METADATA$", name):
                path = Path(name)
                require(path.is_file() and path.stat().st_size <= 1024**2, "Invalid system metadata")
                meta = Parser().parsestr(path.read_text())
                require(meta["Name"].lower() == "urllib3", "Unexpected package metadata")
                distro_metadata.append(meta["Version"])
    versions = sorted(set([r["version"] for r in embedded] + distro_metadata))
    require(all(re.fullmatch(r"[0-9][A-Za-z0-9.+!_-]*", v) for v in versions), "Invalid version")
    osv = list(HELPERS["osv_review"](work, "system-umu", [("PyPI", "urllib3", v) for v in versions]))
    require(len(osv) == len(versions), "Incomplete OSV response")
    managed_findings = [r for r in managed["osv"] if r["name"] == "urllib3"]
    result = {"revision": report["revision"], "managed_umu": managed_findings,
              "system_packages": observed, "system_umu_files": files,
              "embedded_urllib3": embedded, "system_urllib3_metadata": distro_metadata,
              "system_urllib3_osv": osv, "publication": "BLOCKED",
              "limits": ["Read-only observed host, not proof of actual import resolution",
                         "No system or managed runtime automatically declared safe",
                         "No code executed from inspected archives; no package installation",
                         "OSV matches require fix and distro backport review"]}
    (output / "umu-system-comparison.json").write_text(json.dumps(result, indent=2, sort_keys=True) + "\n")
    print("SYSTEM", json.dumps(observed), flush=True)
    print("EMBEDDED", json.dumps(embedded), "DISTRO METADATA", json.dumps(distro_metadata), flush=True)
    for row in managed_findings + osv:
        print("URLLIB3", json.dumps(row, sort_keys=True), flush=True)
    require(not any(r["status"] in {"OPEN_QUERY_FAILED", "OPEN_PAGINATION"} for r in osv),
            "Incomplete system urllib3 query")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
