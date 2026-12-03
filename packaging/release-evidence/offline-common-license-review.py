"""Resolve notice links within the historical package namespace without following filesystem links."""
import json
import posixpath
import sys
from pathlib import Path


def main():
    source, output = map(Path, sys.argv[1:])
    report = json.loads(source.read_text())
    packages = report["packages"]
    assert len(packages) == 322
    assert sum(len(p["notices"]) for p in packages.values()) == 286
    assert sum(len(p["notice_links"]) for p in packages.values()) == 26
    files, links = {}, {}
    for name, package in packages.items():
        for path, digest in package["notices"].items():
            files.setdefault(path, []).append({"package": name, "sha256": digest})
        for path, entry in package["notice_links"].items():
            links.setdefault(path, []).append({"package": name, **entry})

    def resolve(path, entry, seen):
        target = entry["target"]
        if entry["type"] == "hardlink":
            target = posixpath.normpath(target.lstrip("/"))
        else:
            target = posixpath.normpath(posixpath.join(posixpath.dirname(path), target)) if not target.startswith("/") else posixpath.normpath(target.lstrip("/"))
        if target == ".." or target.startswith("../") or target in seen:
            return []
        if target in files and target not in links:
            return files[target]
        if target in links and target not in files and len(links[target]) == 1:
            return resolve(target, links[target][0], seen | {target})
        return []

    rows = []
    for path, entries in sorted(links.items()):
        for entry in entries:
            matches = resolve(path, entry, {path})
            status = "EXACT_NOTICE_TARGET" if len(matches) == 1 else "OPEN_AMBIGUOUS_OR_MISSING"
            rows.append({"path": path, **entry, "matches": matches, "status": status})
    common = [{"path": path, "providers": providers} for path, providers in sorted(files.items())
              if path.startswith("usr/share/licenses/common/")]
    output.mkdir(parents=True, exist_ok=True)
    (output / "offline-common-license-review.json").write_text(json.dumps({
        "snapshot": report["snapshot"], "links": rows, "common_notice_files": common,
        "limits": ["Logical archive path comparison only; no installation or filesystem link traversal",
                   "Common license text presence does not establish applicability to a package",
                   "Missing, ambiguous or non-notice targets remain OPEN"],
    }, indent=2, sort_keys=True) + "\n")
    print("PASS: reviewed 26 notice links")
    print("Resolved unique notice targets:", sum(r["status"] == "EXACT_NOTICE_TARGET" for r in rows))
    print("Common notice paths:", len(common))


if __name__ == "__main__":
    main()
