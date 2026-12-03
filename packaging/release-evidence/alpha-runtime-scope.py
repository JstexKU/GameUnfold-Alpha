"""Resolve an observed read-only host dependency graph, not historical runtime proof."""
import json
import re
import subprocess
import sys
from pathlib import Path

from review_alpha_candidate import fetch
from verify_alpha_baseline import ROOT, require


def paragraphs(raw):
    result = {}
    key = None
    for line in raw.splitlines():
        if line.startswith("%") and line.endswith("%"):
            key = line[1:-1]
            result[key] = []
        elif line and key:
            result[key].append(line)
    return result


def database(root):
    packages = {}
    for folder in sorted(root.iterdir()):
        path = folder / "desc"
        if not path.is_file():
            continue
        row = paragraphs(path.read_text())
        name, = row["NAME"]
        version, = row["VERSION"]
        require(name not in packages, "Duplicate local package")
        packages[name] = {"version": version, "depends": row.get("DEPENDS", []),
                          "provides": row.get("PROVIDES", []),
                          "licenses": row.get("LICENSE", [])}
    require(packages, "Empty package database")
    return packages


def compare(left, op, right):
    value = int(subprocess.check_output(["vercmp", left, right], text=True, timeout=5))
    return {"=": value == 0, ">": value > 0, "<": value < 0,
            ">=": value >= 0, "<=": value <= 0}[op]


def split(spec):
    match = re.fullmatch(r"([^<>=]+)(?:(>=|<=|=|>|<)(.+))?", spec)
    require(match is not None, f"Bad dependency: {spec}")
    return match.groups()


def resolve(spec, packages, providers):
    name, op, version = split(spec)
    result = set()
    if name in packages and (not op or compare(packages[name]["version"], op, version)):
        result.add(name)
    for provider, provided in providers.get(name, []):
        if not op or (provided and compare(provided, op, version)):
            result.add(provider)
    return sorted(result)


def closure(roots, packages):
    providers = {}
    for name, row in packages.items():
        for spec in row["provides"]:
            virtual, op, version = split(spec)
            require(op in (None, "="), "Unexpected provides constraint")
            providers.setdefault(virtual, []).append((name, version))
    visited, edges, missing, ambiguous = set(), {}, [], []
    queue = [(None, spec) for spec in roots]
    while queue:
        origin, spec = queue.pop()
        candidates = resolve(spec, packages, providers)
        edges.setdefault(origin or "<root>", {})[spec] = candidates
        if not candidates:
            missing.append({"from": origin, "spec": spec})
        if len(candidates) > 1:
            ambiguous.append({"from": origin, "spec": spec, "candidates": candidates})
        for name in candidates:
            if name not in visited:
                visited.add(name)
                queue.extend((name, dep) for dep in packages[name]["depends"])
    return visited, edges, missing, ambiguous


def selftest():
    packages = {
        "app": {"version": "1-1", "depends": ["virtual>=2", "absent"], "provides": []},
        "a": {"version": "1-1", "depends": [], "provides": ["virtual=2"]},
        "b": {"version": "3-1", "depends": [], "provides": ["virtual=3"]},
        "old": {"version": "1-1", "depends": [], "provides": ["virtual=1"]},
    }
    names, _, missing, ambiguous = closure(["app"], packages)
    require(names == {"app", "a", "b"} and len(missing) == len(ambiguous) == 1,
            "Dependency resolution regression")


def main(work):
    selftest()
    pin = json.loads((ROOT / "docs/release-evidence/alpha-native-review-pin.json").read_text())
    review = fetch(work, "native", pin, pin["run"])
    candidate = json.loads((review / "native-build-review.json").read_text())
    expected = json.loads((ROOT / "docs/release-evidence/alpha-candidate.json").read_text())
    require(candidate["revision"] == expected["revision"], "Candidate revision mismatch")
    original_pin = json.loads((ROOT / "docs/release-evidence/alpha-review-pin.json").read_text())
    original = fetch(work, "original", original_pin, original_pin["run"])
    direct = json.loads((original / "candidate-review.json").read_text())
    require(direct["package_sha256"] == candidate["package_sha256"], "Candidate hash mismatch")
    packages = database(Path("/var/lib/pacman/local"))
    required = ["python>=3.12", "pyside6>=6.8", "shiboken6", "qt6-svg", "qt6-wayland",
                "umu-launcher", "libtorrent-rasterbar"]
    require({r["name"] for r in direct["native_direct_dependencies"] if r["role"] == "required"}
            == {split(spec)[0] for spec in required}, "Required roots differ")
    optional = [r["name"] for r in direct["native_direct_dependencies"] if r["role"] == "optional"]
    require(set(optional) == {"sdl2-compat", "gamemode", "mangohud", "bubblewrap",
                              "7zip", "innoextract", "vulkan-tools", "mesa-utils"}, "Optional roots differ")
    base, base_edges, base_missing, base_ambiguous = closure(required, packages)
    extra, extra_edges, extra_missing, extra_ambiguous = closure(optional, packages)
    rows = []
    for name, row in candidate["packages"].items():
        scope = "observed-required" if name in base else (
            "observed-optional" if name in extra else "outside-observed-closure")
        current = packages.get(name, {})
        for advisory in row["advisories"]:
            if advisory["status"].startswith("OPEN"):
                rows.append({"name": name, "build_version": row["version"],
                             "observed_version": current.get("version"), "scope": scope, **advisory})
    counts = {scope: sum(r["scope"] == scope for r in rows) for scope in
              ("observed-required", "observed-optional", "outside-observed-closure")}
    selected = base | extra
    mismatch = [name for name in sorted(selected)
                if candidate["packages"].get(name, {}).get("version") != packages[name]["version"]]
    result = {"revision": candidate["revision"], "package_sha256": candidate["package_sha256"],
              "required_count": len(base), "optional_additional_count": len(extra - base),
              "required_edges": base_edges, "optional_edges": extra_edges,
              "required_missing": base_missing, "optional_missing": extra_missing,
              "ambiguous": base_ambiguous + extra_ambiguous, "version_mismatches": mismatch,
              "observed_packages": {n: packages[n] for n in sorted(selected)},
              "open_records": rows, "counts": counts, "publication": "BLOCKED",
              "limits": ["Observed runner local database, not exact historical dependency metadata",
                         "Outside observed closure is not proof of no runtime or build relevance",
                         "Dynamic libraries, drivers, downloaded runtimes and user system vary",
                         "Missing roots, provider ambiguity and version mismatches remain explicit"]}
    output = work / "reports"
    output.mkdir()
    (output / "runtime-scope.json").write_text(json.dumps(result, indent=2, sort_keys=True) + "\n")
    print("SCOPE", json.dumps(counts, sort_keys=True), flush=True)
    print("REQUIRED", len(base), "OPTIONAL ADDITIONAL", len(extra - base),
          "VERSION MISMATCHES", len(mismatch), "MISSING REQUIRED", len(base_missing), flush=True)
    for row in rows:
        if row["scope"] != "outside-observed-closure":
            print("REVIEW", json.dumps(row, sort_keys=True), flush=True)


if __name__ == "__main__":
    main(Path(sys.argv[1]))
