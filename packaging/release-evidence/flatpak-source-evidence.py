"""Collect exact-version Flatpak source candidates; no build equivalence inferred."""
import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path
from urllib.parse import urlparse

MAX_BYTES = 128 * 1024 * 1024
UMU_COMMIT = "cf3d1b107147480c447ffbfb3f789dc74335074c"
UMU_VERSIONS = {"umu-launcher": "1.4.4", "python-xlib": "0.33", "six": "1.17.0",
                "truststore": "0.10.4", "urllib3": "2.7.0"}
WHEEL_VERSIONS = {"setuptools": "84.2.1", "wheel": "0.48.0", "libtorrent": "2.0.16"}
KRB_HASH = "fe90af8441ad9fa9b064b8e53077cefb782a96f8a68276b031dc54af1789ff0b"


def digest(path):
    with path.open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def fetch(url, path, limit):
    assert urlparse(url).scheme == "https"
    result = subprocess.run(["curl", "--fail", "--location", "--proto", "=https",
                             "--proto-redir", "=https", "--connect-timeout", "15",
                             "--max-time", "180", "--retry", "1", "--max-filesize", str(limit),
                             "--silent", "--show-error", "--output", str(path), url],
                            check=False)
    if result.returncode or not path.is_file() or not 0 < path.stat().st_size <= limit:
        path.unlink(missing_ok=True)
        return False
    return True


def source_archive(output, name, version):
    assert re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_.-]*", name)
    assert re.fullmatch(r"[0-9][a-zA-Z0-9.+-]*", version)
    target = output / "metadata" / f"{name}-{version}.json"
    target.parent.mkdir(exist_ok=True)
    url = f"https://pypi.org/pypi/{name}/{version}/json"
    row = {"name": name, "version": version, "metadata_url": url,
           "build_correspondence": "OPEN", "status": "OPEN_METADATA_UNAVAILABLE"}
    if not fetch(url, target, 8 * 1024 * 1024):
        return row
    data = json.loads(target.read_text())
    assert data["info"]["version"] == version
    candidates = [item for item in data["urls"] if item["packagetype"] == "sdist"
                  and not item.get("yanked")]
    row["metadata_sha256"] = digest(target)
    row["status"] = "OPEN_NO_UNIQUE_SDIST"
    if len(candidates) != 1:
        return row
    candidate = candidates[0]
    filename, expected = candidate["filename"], candidate["digests"]["sha256"]
    assert re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9._+-]*", filename)
    assert re.fullmatch(r"[a-f0-9]{64}", expected)
    assert urlparse(candidate["url"]).scheme == "https"
    assert urlparse(candidate["url"]).hostname == "files.pythonhosted.org"
    row.update(filename=filename, sha256=expected, size=candidate["size"], url=candidate["url"])
    if not 0 < candidate["size"] <= MAX_BYTES:
        row["status"] = "OPEN_SIZE_LIMIT"
        return row
    path = output / "source-candidates" / name / filename
    path.parent.mkdir(parents=True, exist_ok=True)
    if not fetch(candidate["url"], path, candidate["size"]):
        row["status"] = "OPEN_DOWNLOAD_FAILED"
        return row
    if path.stat().st_size != candidate["size"] or digest(path) != expected:
        path.unlink()
        row["status"] = "OPEN_DIGEST_MISMATCH"
        return row
    row["status"] = "VERIFIED_PYPI_SDIST_CANDIDATE"
    return row


def main():
    location, scope = sys.argv[1:]
    root = Path(location)
    output = root / "reports"
    rows = []
    if scope == "umu":
        report = json.loads((root / "input/umu-vendored-license-register.json").read_text())
        assert {n: v["version"] for n, v in report["distributions"].items()} == UMU_VERSIONS
        for name, version in UMU_VERSIONS.items():
            rows.append(source_archive(output, name, version))
        url = f"https://codeload.github.com/Open-Wine-Components/umu-launcher/tar.gz/{UMU_COMMIT}"
        path = output / "source-candidates/umu-launcher/upstream-commit.tar.gz"
        path.parent.mkdir(parents=True, exist_ok=True)
        row = {"name": "umu-launcher-git", "commit": UMU_COMMIT, "url": url,
               "status": "OPEN_COMMIT_ARCHIVE_UNAVAILABLE", "build_correspondence": "OPEN"}
        if fetch(url, path, MAX_BYTES):
            row.update(status="COMMIT_ARCHIVE_CANDIDATE", sha256=digest(path),
                       size=path.stat().st_size)
        rows.append(row)
    elif scope == "wheels":
        report = json.loads((root / "input/flatpak-wheel-review.json").read_text())
        lock = report["wheel_lock"]
        assert len(lock) == 5
        for name, version in WHEEL_VERSIONS.items():
            assert lock[name]["filename"].split("-")[1] == version
            row = source_archive(output, name, version)
            row["historical_wheel_sha256"] = lock[name]["digests"]["sha256"]
            rows.append(row)
        assert lock["PySide6-Essentials"]["filename"].split("-")[1] == "6.12.0"
        assert lock["shiboken6"]["filename"].split("-")[1] == "6.12.0"
        rows.append({"name": "Qt/PySide/Shiboken", "status": "OPEN_SEPARATE_QT_GATE"})
    elif scope == "kerberos":
        report = json.loads((root / "input/kerberos-notice-review.json").read_text())
        assert report["archive_sha256"] == KRB_HASH and report["version"] == "1.22.3"
        assert len(report["native_candidates"]) == 16
        url = "https://kerberos.org/dist/krb5/1.22/krb5-1.22.3.tar.gz"
        path = output / "source-candidates/krb5-1.22.3.tar.gz"
        path.parent.mkdir(parents=True)
        row = {"name": "krb5", "version": "1.22.3", "url": url, "sha256": KRB_HASH,
               "status": "OPEN_DOWNLOAD_FAILED", "build_correspondence": "OPEN",
               "native_candidates": report["native_candidates"]}
        if fetch(url, path, MAX_BYTES):
            if digest(path) == KRB_HASH:
                row.update(status="VERIFIED_RECIPE_ARCHIVE_CANDIDATE", size=path.stat().st_size)
            else:
                path.unlink()
                row["status"] = "OPEN_DIGEST_MISMATCH"
        rows.append(row)
    else:
        raise ValueError(scope)
    for row in rows:
        print(row["status"], row["name"], row.get("version", ""), flush=True)
    (output / "flatpak-source-evidence.json").write_text(json.dumps({
        "scope": scope, "rows": rows, "release_status": "NO-GO",
        "limits": ["PyPI exact-version sdist hashes verified against HTTPS metadata, not build provenance",
                   "Git commit archive hash observed, not independent upstream signature verification",
                   "External runtime, vendored code, patches and corresponding source obligations remain OPEN",
                   "No build, installation or release"],
    }, indent=2, sort_keys=True) + "\n")
    print("PASS: collected bounded source candidate report; inspect OPEN rows")


if __name__ == "__main__":
    main()
