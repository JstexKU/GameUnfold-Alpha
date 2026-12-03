"""Report exact Ubuntu source versions in authenticated APT indexes, without downloads."""
import json
import re
import sys
from pathlib import Path


def paragraphs(text):
    for paragraph in text.split("\n\n"):
        fields = {}
        key = None
        for line in paragraph.splitlines():
            if line.startswith((" ", "\t")) and key:
                fields[key] += "\n" + line.strip()
            elif ":" in line:
                key, value = line.split(":", 1)
                fields[key] = value.strip()
            elif line:
                raise ValueError(f"Unexpected control line: {line!r}")
        if fields:
            yield fields


def files(record):
    directory = record["Directory"]
    assert re.fullmatch(r"pool/[a-zA-Z0-9+./_-]+", directory)
    assert ".." not in directory.split("/")
    entries = []
    for line in record["Checksums-Sha256"].splitlines():
        if not line.strip():
            continue
        sha, size, name = line.split()
        assert re.fullmatch(r"[a-f0-9]{64}", sha)
        assert size.isdecimal() and int(size) > 0
        assert re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9.+~_-]*", name)
        entries.append({"name": name, "size": int(size), "sha256": sha})
    assert entries and len({item["name"] for item in entries}) == len(entries)
    assert sum(item["name"].endswith(".dsc") for item in entries) == 1
    return {"directory": directory, "files": sorted(entries, key=lambda item: item["name"])}


def main():
    mode, raw_root = sys.argv[1:]
    root = Path(raw_root)
    pins = json.loads((root / "input/appimage-source-pins.json").read_text())["source_pins"]
    assert len(pins) == len({(p["source"], p["version"]) for p in pins}) == 71
    names = sorted({p["source"] for p in pins})
    for name in names:
        assert re.fullmatch(r"[a-z0-9][a-z0-9+.-]*", name)
    if mode == "prepare":
        (root / "names.txt").write_text("\n".join(names) + "\n")
        return
    assert mode == "report"
    results = []
    for pin in pins:
        name, version = pin["source"], pin["version"]
        metadata = root / "metadata"
        code = int((metadata / f"{name}.status").read_text())
        records = list(paragraphs((metadata / f"{name}.txt").read_text()))
        matching = [files(r) for r in records
                    if r.get("Package") == name and r.get("Version") == version]
        distinct = {json.dumps(item, sort_keys=True) for item in matching}
        status = ("OPEN_QUERY_FAILED" if code else
                  "OPEN_EXACT_VERSION_NOT_INDEXED" if not matching else
                  "OPEN_CONFLICTING_INDEX_RECORDS" if len(distinct) != 1 else
                  "EXACT_SOURCE_METADATA_FOUND")
        results.append({"source": name, "version": version, "status": status,
                        "records": [json.loads(item) for item in sorted(distinct)],
                        "indexed_versions": sorted({r["Version"] for r in records
                                                    if r.get("Package") == name and "Version" in r}),
                        "query_exit_code": code,
                        "query_diagnostics": (metadata / f"{name}.err").read_text()})
        print(status, name, version)
    counts = {status: sum(r["status"] == status for r in results)
              for status in sorted({r["status"] for r in results})}
    (root / "reports/appimage-source-availability.json").write_text(json.dumps({
        "rows": results, "counts": counts, "release_status": "NO-GO",
        "limits": ["Current authenticated Ubuntu container indexes only; absence is not global unavailability",
                   "Source file hashes are metadata, not downloaded or verified archive bytes",
                   "Exact build correspondence and source delivery remain OPEN"],
    }, indent=2, sort_keys=True) + "\n")
    print("PASS: assessed 71 source candidates", counts)
    assert all(r["query_exit_code"] == 0 for r in results), "Source metadata query failed"


if __name__ == "__main__":
    main()
