"""Read-only official PyPI availability probe; never approve a Qt security gate."""
import json
import re
import subprocess
import sys
from pathlib import Path
from urllib.parse import urljoin, urlsplit

PROJECTS = ("PySide6", "PySide6-Essentials", "PySide6-Addons", "shiboken6")


def request(url, accept):
    raw = subprocess.check_output(
        ["curl", "--fail", "--silent", "--show-error", "--location",
         "--proto", "=https", "--proto-redir", "=https", "--connect-timeout", "8",
         "--max-time", "20", "--retry", "1", "--retry-all-errors",
         "--retry-max-time", "25", "--header", "Accept: " + accept, url],
        timeout=55,
    )
    return json.loads(raw)


def stable(version):
    return bool(re.fullmatch(r"6\.\d+\.\d+", version))


def version_key(version):
    return tuple(map(int, version.split(".")))


def parse(project, files):
    candidates = {}
    versions = set()
    normalized = project.replace("-", "_").lower()
    for f in files:
        filename = f["filename"]
        match = re.fullmatch(r"([^-]+)-(6\.\d+\.\d+)-[^-]+-abi3-(.+)\.whl", filename)
        if not match or match[1].lower() != normalized or f.get("yanked", False):
            continue
        version, platform = match.group(2, 3)
        versions.add(version)
        if version_key(version) < (6, 12, 1):
            continue
        if not any(p.startswith("manylinux") and p.endswith("_x86_64") for p in platform.split(".")):
            continue
        digest = f.get("digests", f.get("hashes", {})).get("sha256", "")
        url = urljoin("https://pypi.org/", f["url"])
        if not re.fullmatch(r"[a-f0-9]{64}", digest) or urlsplit(url).scheme != "https":
            raise ValueError("Invalid wheel metadata")
        if urlsplit(url).hostname != "files.pythonhosted.org":
            raise ValueError("Unexpected wheel host")
        candidates.setdefault(version, []).append({"filename": filename, "sha256": digest, "url": url})
    return candidates, versions


def probe(project):
    errors = []
    try:
        data = request(f"https://pypi.org/pypi/{project}/json", "application/json")
        if not data["releases"]:
            raise ValueError("Empty release index")
        candidates, _ = parse(project, [f for files in data["releases"].values() for f in files])
        return {"latest": data["info"]["version"], "source": "project-json", "candidates": candidates}
    except (OSError, ValueError, KeyError, TypeError, IndexError, subprocess.SubprocessError) as error:
        errors.append(f"project-json: {error}")
    try:
        data = request(f"https://pypi.org/simple/{project.lower()}/",
                       "application/vnd.pypi.simple.v1+json")
        if not data["files"]:
            raise ValueError("Empty simple index")
        candidates, versions = parse(project, data["files"])
        if not versions:
            raise ValueError("No recognizable stable ABI3 wheels in simple index")
        return {"latest_stable_abi3_observed": max(versions, key=version_key),
                "source": "simple-json", "candidates": candidates, "fallback_errors": errors}
    except (OSError, ValueError, KeyError, TypeError, IndexError, subprocess.SubprocessError) as error:
        errors.append(f"simple-json: {error}")
    return {"source": None, "candidates": {}, "errors": errors}


def main():
    output = Path(sys.argv[1])
    results = {}
    for project in PROJECTS:
        results[project] = probe(project)
        output.mkdir(parents=True, exist_ok=True)
        (output / "partial-results.json").write_text(json.dumps(results, indent=2, sort_keys=True) + "\n")
        print(project, json.dumps(results[project], sort_keys=True), flush=True)
    incomplete = any(r["source"] is None for r in results.values())
    shared = sorted(set.intersection(*(set(r["candidates"]) for r in results.values())),
                    key=version_key)
    status = ("BLOCKED_METADATA_UNAVAILABLE" if incomplete else
              "CANDIDATE_REQUIRES_VERIFICATION" if shared else "BLOCKED_NO_MATCHING_WHEELS")
    report = {"projects": results, "shared_candidates": shared, "status": status,
              "release_status": "NO-GO",
              "limits": ["Official PyPI metadata only; no downloaded wheels or embedded Qt verification",
                         "Network failure is not evidence that wheels are unavailable",
                         "ABI, target distro, current advisories and corresponding source require review"]}
    output.mkdir(parents=True, exist_ok=True)
    (output / "qt-wheel-availability.json").write_text(json.dumps(report, indent=2, sort_keys=True) + "\n")
    print("Status:", status)
    if incomplete:
        raise SystemExit(1)
    print("PASS: official PyPI availability metadata collected")


if __name__ == "__main__":
    main()
