"""Aggregate verified private AppImage notice evidence; never authorize distribution."""
import hashlib
import json
import shutil
import sys
from pathlib import Path


def main():
    root, output, recipe = map(Path, sys.argv[1:])
    def read(scope, name):
        return json.loads((root / scope / name).read_text())

    qt = read("qt", "qt-source-obligations.json")
    qt_rows = [r for r in qt["binary_source_candidates"] if r["format"] == "appimage"]
    assert len(qt_rows) == 235
    native = read("expanded", "ubuntu-native-expanded-notices.json")
    assert len(native["native_matches"]) == 94 and all(r["matches"] for r in native["native_matches"])
    assert len(native["packages"]) == 221
    python = read("cpython", "cpython-notices.json")
    assert len(python["native_matches"]) == 47 and all(r["matches"] for r in python["native_matches"])
    stdlib = read("stdlib", "cpython-stdlib-review.json")
    assert stdlib["counts"] == {"EXACT_BYTES": 626, "OPEN_BYTECODE_ORIGIN": 573}
    assert len(stdlib["symlinks"]) == 2
    assert len(read("static", "runtime-static-dependencies.json")["families"]) == 4
    scopes = ("qt", "runtime", "alpine", "static", "ubuntu", "expanded", "cpython", "stdlib")
    index = {}
    counts = {}
    output.mkdir(parents=True, exist_ok=True)
    for scope in scopes:
        counts[scope] = 0
        for src in sorted((root / scope).rglob("*")):
            if src.is_symlink():
                raise ValueError(f"Unexpected symlink: {src}")
            if not src.is_file():
                continue
            rel = src.relative_to(root / scope)
            dest = output / "evidence" / scope / rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(src, dest)
            with dest.open("rb") as handle:
                digest = hashlib.file_digest(handle, "sha256").hexdigest()
            index[dest.relative_to(output).as_posix()] = digest
            if rel.parts[0] == "original-notices":
                counts[scope] += 1
    assert counts["qt"] == 314 and counts["runtime"] == 5 and counts["alpine"] == 7
    assert counts["cpython"] == 4
    shutil.copytree(recipe, output / "upstream-runtime-recipes")
    for path in sorted((output / "upstream-runtime-recipes").rglob("*")):
        if path.is_file():
            index[path.relative_to(output).as_posix()] = hashlib.sha256(path.read_bytes()).hexdigest()
    missing_notices = sorted({m["package"] for row in native["native_matches"] for m in row["matches"]
                              if not native["packages"][m["package"]].get("notices")})
    report = {
        "release_status": "NO-GO",
        "scope": "Private historical AppImage evidence, not final THIRD_PARTY_NOTICES",
        "elf_occurrences": {"qt_open": 235, "ubuntu_exact_bytes": 94, "cpython_exact_bytes": 47},
        "notice_counts_by_scope": counts,
        "matched_packages_without_regular_notice": missing_notices,
        "open": ["Qt 6.12.0 security gate; exact corresponding source and LGPL obligations",
                 "Runtime static libfuse relink/source requirements and exact Alpine revisions",
                 "Ubuntu package notice applicability, symlinked copyright and common license texts",
                 "CPython 573 bytecode files and two symlinks, upstream notices and distro patches",
                 "Non-ELF site-packages, application assets, external dependencies and final package review",
                 "Owner license decision, signing and physical acceptance"],
        "limits": ["Qt kit includes all reviewed formats and source candidates, not only shipped AppImage code",
                   "Expanded Ubuntu kit contains build-only package notices; no distribution scope inferred",
                   "All evidence is historical and does not clear a future release"],
    }
    (output / "appimage-license-evidence.json").write_text(json.dumps(report, indent=2, sort_keys=True) + "\n")
    (output / "evidence-index.json").write_text(json.dumps(index, indent=2, sort_keys=True) + "\n")
    print("PASS: private AppImage evidence kit; 376 ELF occurrences reconciled")
    print("Original notice counts:", json.dumps(counts, sort_keys=True))
    print("Matched packages without regular notice:", len(missing_notices))
    print("NO-GO: release obligations remain open")


if __name__ == "__main__":
    main()
