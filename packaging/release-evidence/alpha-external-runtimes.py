"""Review live external runtime metadata and bounded UMU payload without execution."""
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

from verify_alpha_baseline import ROOT, require

HELPERS = runpy.run_path(str(Path(__file__).with_name("historical-security-review.py")))
PROVIDERS = {"umu": "Open-Wine-Components/umu-launcher",
             "ge": "GloriousEggroll/proton-ge-custom",
             "cachyos": "CachyOS/proton-cachyos"}


def download(url, path, limit):
    subprocess.run(["curl", "--fail", "--location", "--proto", "=https",
                    "--proto-redir", "=https", "--connect-timeout", "15",
                    "--max-time", "120", "--retry", "2", "--max-filesize", str(limit),
                    "--silent", "--show-error", "--output", str(path), url],
                   check=True, timeout=300)
    require(0 < path.stat().st_size <= limit, "Unexpected download size")
    return path.read_bytes()


def catalog(provider, output):
    repository = PROVIDERS[provider]
    data = json.loads(download(f"https://api.github.com/repos/{repository}/releases?per_page=30",
                               output / f"{provider}-catalog.json", 8 * 1024**2))
    rows = []
    for item in data[:30]:
        if item.get("draft") or item.get("prerelease"):
            continue
        tag = item.get("tag_name", "")
        if provider == "umu" and re.fullmatch(r"[0-9]{1,5}\.[0-9]{1,5}\.[0-9]{1,5}", tag):
            names = [f"umu-launcher-{tag}-zipapp.tar"]
        elif provider == "ge" and re.fullmatch(r"GE-Proton[0-9][A-Za-z0-9._-]*", tag):
            names = [tag + ".tar.gz"]
        elif provider == "cachyos" and re.fullmatch(r"cachyos-[0-9]+(?:\.[0-9]+)+-[0-9]{8}-slr", tag):
            names = [f"proton-{tag}-{arch}.tar.xz" for arch in ("x86_64", "x86_64_v3")]
        else:
            continue
        assets = item.get("assets", [])
        base = f"https://github.com/{repository}/releases/download/{tag}/"
        for name in names:
            matches = [a for a in assets if a["name"] == name]
            if len(matches) != 1:
                continue
            asset = matches[0]
            size = asset.get("size")
            digest = asset.get("digest") or ""
            if asset.get("browser_download_url") != base + name or type(size) is not int:
                continue
            if not 0 < size <= (16 * 1024**2 if provider == "umu" else 4 * 1024**3):
                continue
            if provider != "ge" and not re.fullmatch(r"sha256:[a-f0-9]{64}", digest):
                continue
            row = {"tag": tag, "name": name, "size": size, "url": base + name,
                   "api_digest": digest, "release_page": f"https://github.com/{repository}/releases/tag/{tag}"}
            if provider != "umu":
                checksum = name.removesuffix(".tar.gz").removesuffix(".tar.xz") + ".sha512sum"
                checks = [a for a in assets if a["name"] == checksum
                          and a.get("browser_download_url") == base + checksum]
                if len(checks) != 1:
                    continue
                row["checksum_url"] = base + checksum
            rows.append(row)
        if rows and provider != "umu":
            break
    if provider == "umu":
        rows.sort(key=lambda r: tuple(map(int, r["tag"].split("."))), reverse=True)
        rows = rows[:1]
    require(rows, f"No supported official release: {provider}")
    return rows


def inspect_umu(row, work):
    raw = download(row["url"], work / "umu.tar", row["size"])
    require(len(raw) == row["size"] and "sha256:" + hashlib.sha256(raw).hexdigest() == row["api_digest"],
            "UMU asset mismatch")
    with tarfile.open(fileobj=io.BytesIO(raw), mode="r:") as archive:
        members = archive.getmembers()
        require(len(members) <= 8, "Unexpected UMU archive")
        selected = [m for m in members if m.name == "umu/umu-run"]
        require(len(selected) == 1 and selected[0].isfile()
                and 0 < selected[0].size <= 16 * 1024**2, "Invalid UMU executable")
        with archive.extractfile(selected[0]) as handle:
            payload = handle.read()
    require(payload.startswith(b"#!/usr/bin/env python3\n"), "Invalid zipapp header")
    distributions = {}
    with zipfile.ZipFile(io.BytesIO(payload)) as archive:
        entries = archive.infolist()
        require(len(entries) <= 20000 and sum(i.file_size for i in entries) <= 128 * 1024**2,
                "Unexpected zipapp inventory")
        require(archive.namelist().count("__main__.py") == 1, "Missing entry point")
        for item in entries:
            if not re.fullmatch(r"[^/]+\.dist-info/METADATA", item.filename):
                continue
            require(item.file_size <= 1024**2, "Oversized metadata")
            metadata = Parser().parsestr(archive.read(item).decode("utf-8"))
            name = metadata["Name"].lower().replace("_", "-")
            version = metadata["Version"]
            require(name not in distributions and re.fullmatch(r"[a-z0-9][a-z0-9.-]*", name)
                    and re.fullmatch(r"[0-9][A-Za-z0-9.+!_-]*", version), "Invalid distribution")
            distributions[name] = {"version": version, "license": metadata.get("License"),
                                   "license_expression": metadata.get("License-Expression")}
    require("urllib3" in distributions, "Missing urllib3 inventory")
    identities = [("PyPI", n, r["version"]) for n, r in sorted(distributions.items())]
    findings = list(HELPERS["osv_review"](work, "umu", identities))
    require(len(findings) == len(identities), "Incomplete OSV results")
    row.update(executable_sha256=hashlib.sha256(payload).hexdigest(),
               distributions=distributions, osv=findings)
    for result in findings:
        print("UMU OSV", result["name"], result["version"], result["status"], flush=True)
    require(not any(r["status"] in {"OPEN_QUERY_FAILED", "OPEN_PAGINATION"} for r in findings),
            "Incomplete UMU security query")


def main(work):
    output = work / "reports"
    output.mkdir()
    report = {"revision": json.loads((ROOT / "docs/release-evidence/alpha-candidate.json").read_text())["revision"],
              "providers": {}, "publication": "BLOCKED",
              "limits": ["External runtime acquisition, not bundled Arch application payload",
                         "Proton archive metadata and checksum files only; no full Proton payload audit",
                         "UMU metadata is not complete native or vendored-code inventory",
                         "Checksums from upstream are not independent publisher signatures"]}
    for provider in PROVIDERS:
        rows = catalog(provider, output)
        report["providers"][provider] = rows
        for index, row in enumerate(rows):
            print("RUNTIME", provider, row["tag"], row["name"], row["size"], flush=True)
            if provider == "umu":
                inspect_umu(row, work)
            else:
                checksum = download(row["checksum_url"], output / f"{provider}-{index}.sha512sum", 65536)
                matches = []
                for line in checksum.decode().splitlines():
                    parts = line.split(maxsplit=1)
                    if len(parts) == 2 and parts[1].lstrip("*") == row["name"]:
                        matches.append(parts[0])
                require(len(matches) == 1 and re.fullmatch(r"[a-fA-F0-9]{128}", matches[0]),
                        "Invalid upstream checksum file")
                row["published_sha512"] = matches[0].lower()
                row["payload_verified"] = False
    (output / "external-runtime-review.json").write_text(json.dumps(report, indent=2, sort_keys=True) + "\n")
    print("PASS: external catalog and UMU metadata review; publication BLOCKED")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
