"""Identify bounded upgrade candidates without modifying a release or installing code."""
import hashlib
import io
import json
import re
import runpy
import subprocess
import sys
import tarfile
import zipfile
from email.parser import Parser
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path(__file__).parent
HELPERS = runpy.run_path(str(ROOT / "historical-security-review.py"))
SOURCE = runpy.run_path(str(ROOT / "appimage-source-availability.py"))
VERSION = re.compile(r"[0-9][A-Za-z0-9.+:~\-]*")
MAX_BYTES = 32 * 1024 * 1024


def read(path):
    return json.loads(path.read_text())


def write(path, data):
    path.write_text(json.dumps(data, indent=2, sort_keys=True) + "\n")


def pins(report):
    assert report["scope"] == "ubuntu" and len(report["records"]) == 107
    values = {(r["name"], r["version"]) for r in report["records"]}
    assert len(values) == 19
    assert all(re.fullmatch(r"[a-z0-9][a-z0-9+.-]*", n) and VERSION.fullmatch(v)
               for n, v in values)
    return dict(values)


def query(root, scope, identities):
    rows = list(HELPERS["osv_review"](root, scope, identities))
    assert len(rows) == len(identities)
    assert {(r["ecosystem"], r["name"], r["version"]) for r in rows} == set(identities)
    return {(r["name"], r["version"]): r for r in rows}


def ubuntu(root, report):
    current = pins(report)
    selected = {}
    for line in (root / "candidate-versions.tsv").read_text().splitlines():
        name, version, relation = line.split("\t")
        assert name in current and name not in selected and VERSION.fullmatch(version)
        assert relation in {"newer", "same", "older"}
        selected[name] = (version, relation)
    assert selected.keys() == current.keys()
    checks = query(root, "ubuntu", [
        ("Ubuntu:24.04:LTS", n, v) for n, (v, relation) in sorted(selected.items())
        if relation == "newer"
    ])
    results = []
    for name, old in sorted(current.items()):
        version, relation = selected[name]
        text = (root / "indexes" / f"{name}.txt").read_text()
        records = [SOURCE["files"](r) for r in SOURCE["paragraphs"](text)
                   if r.get("Package") == name and r.get("Version") == version]
        unique = {json.dumps(record, sort_keys=True) for record in records}
        assert len(unique) == 1
        check = checks.get((name, version))
        status = "OPEN_NO_NEWER_INDEXED_VERSION"
        if check:
            status = ("NEWER_CANDIDATE_NO_OSV_MATCH" if check["status"] == "NO_MATCH_RETURNED"
                      else "OPEN_NEWER_CANDIDATE_" + check["status"])
        row = {"name": name, "historical_version": old, "indexed_version": version,
               "relation": relation, "status": status, "source_record": json.loads(unique.pop()),
               "candidate_osv": check, "build_correspondence": "OPEN"}
        results.append(row)
        print(status, name, old, "->", version, flush=True)
    return results


def umu(root, report):
    assert report["scope"] == "python" and len(report["records"]) == 6
    assert {(r["name"], r["version"]) for r in report["records"]} == {("urllib3", "2.7.0")}
    output = root / "reports"
    result = {"name": "urllib3", "historical_version": "2.7.0",
              "status": "OPEN_UPSTREAM_UMU_REVIEW", "build_correspondence": "OPEN"}
    result["historical_fixed_candidates"] = sorted({
        v for record in report["records"] for v in record["fixed_candidates"]})
    try:
        data = HELPERS["fetch"]("https://pypi.org/pypi/urllib3/json", output / "urllib3-pypi.json")
        version = data["info"]["version"]
        assert re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", version)
        assert any(not item.get("yanked") and item["packagetype"] in {"bdist_wheel", "sdist"}
                   for item in data["urls"])
        result["standalone_pypi_candidate"] = version
    except (ValueError, KeyError, TypeError, OSError, AssertionError) as exc:
        result["pypi_metadata_error"] = str(exc)
    try:
        release = HELPERS["fetch"](
            "https://api.github.com/repos/Open-Wine-Components/umu-launcher/releases/latest",
            output / "umu-release.json")
        tag = release["tag_name"]
        result["upstream_umu_tag"] = tag
        if release.get("draft") or release.get("prerelease") or tag.lstrip("v") == "1.4.4":
            result["status"] = "OPEN_NO_NEW_STABLE_UMU"
            return [result]
        assert re.fullmatch(r"v?[0-9]+\.[0-9]+\.[0-9]+", tag)
        candidates = [a for a in release["assets"] if a["name"] == f"umu-launcher-{tag.lstrip('v')}-zipapp.tar"]
        assert len(candidates) == 1
        asset = candidates[0]
        expected = asset.get("digest") or ""
        url = asset["browser_download_url"]
        assert re.fullmatch(r"sha256:[a-f0-9]{64}", expected)
        assert urlparse(url).hostname == "github.com" and urlparse(url).scheme == "https"
        assert 0 < asset["size"] <= MAX_BYTES
        path = root / "umu-candidate.tar"
        subprocess.run(["curl", "--fail", "--location", "--proto", "=https",
                        "--proto-redir", "=https", "--connect-timeout", "15",
                        "--max-time", "120", "--max-filesize", str(asset["size"]),
                        "--silent", "--show-error", "--output", str(path), url],
                       check=True, timeout=130)
        assert path.stat().st_size == asset["size"]
        assert hashlib.sha256(path.read_bytes()).hexdigest() == expected.split(":", 1)[1]
        with tarfile.open(path, "r:*") as archive:
            member = archive.getmember("umu/umu-run")
            assert member.isfile() and 0 < member.size <= MAX_BYTES
            handle = archive.extractfile(member)
            assert handle is not None
            with handle:
                raw = handle.read()
        with zipfile.ZipFile(io.BytesIO(raw)) as archive:
            names = [name for name in archive.namelist()
                     if re.fullmatch(r"urllib3-[^/]+\.dist-info/METADATA", name)]
            assert len(names) == 1 and archive.getinfo(names[0]).file_size < 1024 * 1024
            metadata = Parser().parsestr(archive.read(names[0]).decode("utf-8"))
            assert metadata["Name"].lower() == "urllib3" and VERSION.fullmatch(metadata["Version"])
            bundled = metadata["Version"]
        result.update(umu_asset_sha256=expected, bundled_urllib3=bundled,
                      umu_zipapp_sha256=hashlib.sha256(raw).hexdigest(),
                      status="OPEN_UPSTREAM_CANDIDATE_REQUIRES_OSV")
        identities = [("PyPI", "urllib3", bundled)]
        standalone = result.get("standalone_pypi_candidate")
        if standalone and standalone != bundled:
            identities.append(("PyPI", "urllib3", standalone))
        checks = query(root, "umu", identities)
        result["bundled_osv"] = checks[("urllib3", bundled)]
        if standalone:
            result["standalone_osv"] = checks[("urllib3", standalone)]
        result["status"] = ("UPSTREAM_UMU_CANDIDATE_NO_OSV_MATCH"
                            if result["bundled_osv"]["status"] == "NO_MATCH_RETURNED"
                            else "OPEN_BUNDLED_" + result["bundled_osv"]["status"])
    except (ValueError, KeyError, TypeError, OSError, AssertionError, tarfile.TarError,
            zipfile.BadZipFile, subprocess.SubprocessError) as exc:
        result["upstream_error"] = str(exc)
    return [result]


def arch(report):
    assert report["scope"] == "arch" and len(report["records"]) == 265
    rows = [r for r in report["records"] if r["status"] == "OPEN_NO_FIXED_VERSION_REVIEW"]
    assert len(rows) == 25
    assert sum(r["status"] == "AT_OR_ABOVE_TRACKER_FIXED" for r in report["records"]) == 240
    return [{**row, "decision": "OPEN_NO_TRACKER_FIXED_VERSION_DO_NOT_ASSUME_SAFE"} for row in rows]


def main():
    mode, location = sys.argv[1:]
    root = Path(location)
    report = read(root / "input/advisory-triage.json")
    if mode == "prepare":
        (root / "pins.tsv").write_text("".join(f"{n}\t{v}\n" for n, v in sorted(pins(report).items())))
        return
    if mode == "ubuntu":
        rows = ubuntu(root, report)
    elif mode == "umu":
        rows = umu(root, report)
    elif mode == "arch":
        rows = arch(report)
    else:
        raise ValueError(mode)
    for row in rows:
        print(row["status"], row["name"], flush=True)
    write(root / "reports/security-remediation-candidates.json", {
        "scope": mode, "rows": rows, "release_status": "NO-GO",
        "limits": ["Candidate metadata only, no dependency change or binary rebuild",
                   "No advisory match is not clearance; actual packaged identity and current review required",
                   "Do not replace a vendored UMU module with an unrelated standalone wheel",
                   "Qt native patch and other static/external component gates remain OPEN"],
    })
    print("CANDIDATES", mode, len(rows), flush=True)


if __name__ == "__main__":
    main()
