"""Aggregate private historical Flatpak license evidence, not release clearance."""
import hashlib
import json
import shutil
import sys
from pathlib import Path


def main():
    root, output, recipe = map(Path, sys.argv[1:])

    def read(scope, name):
        return json.loads((root / scope / name).read_text())

    umu = read("umu", "umu-zipapp-review.json")
    vendored = read("vendored", "umu-vendored-license-register.json")
    kerberos = read("kerberos", "kerberos-notice-review.json")
    wheels = read("wheels", "flatpak-wheel-notices.json")
    runtime = read("runtime", "flatpak-runtime-review.json")
    lock = read("wheel-lock", "flatpak-wheel-review.json")
    qt = read("qt", "qt-source-obligations.json")
    assert umu["zipapp_sha256"] == vendored["zipapp_sha256"]
    assert len(umu["members"]) == 155 and len(umu["notices"]) == 5
    assert len(vendored["distributions"]) == 5
    assert len(kerberos["source_notice_candidates"]) == 11
    assert len(kerberos["native_candidates"]) == 16
    assert len(kerberos["shipped_notice_comparison"]) == 2
    assert all(r["status"] == "EXACT_BYTES" for r in kerberos["shipped_notice_comparison"].values())
    assert len(wheels["wheels"]) == 5
    assert len(wheels["native_matches"]) == 253
    assert sum(bool(r["wheel_matches"]) for r in wheels["native_matches"]) == 230
    assert sum(len(r["vendored_metadata"]) for r in wheels["wheels"].values()) == 12
    assert len(runtime["external_or_unresolved_names"]) == 79
    assert len(runtime["historical_runtime"]["records"]) == 11
    unmatched = {r["path"] for r in wheels["native_matches"] if not r["wheel_matches"]}
    assert unmatched == {r["path"] for r in runtime["wheel_unmatched"]}
    assert len(unmatched) == 23
    qt_rows = [r for r in qt["binary_source_candidates"] if r["format"] == "flatpak"]
    assert len(qt_rows) == 235
    assert {r["path"]: r["sha256"] for r in qt_rows} == {
        r["path"]: r["sha256"] for r in lock["qt_rows"]}
    for name, wheel in wheels["wheels"].items():
        assert wheel["archive_sha256"] == lock["wheel_lock"][name]["digests"]["sha256"]
    scopes = ("qt", "umu", "vendored", "kerberos", "wheels", "runtime", "wheel-lock")
    output.mkdir(parents=True, exist_ok=True)
    index, counts = {}, {}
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
    assert counts["qt"] == 314 and counts["umu"] == 5 and counts["vendored"] == 5
    assert counts["kerberos"] == 11 and counts["wheels"] == 20
    # Retain both UMU evidence artifacts but count their identical original notices only once.
    umu_notices = root / "umu/original-notices"
    for src in umu_notices.rglob("*"):
        if src.is_file():
            assert src.read_bytes() == (root / "vendored/original-notices" / src.relative_to(umu_notices)).read_bytes()
    # The retained upstream recipe includes a hidden .github directory; use a visible
    # evidence filename to ensure upload-artifact does not silently omit the workflow.
    for src in sorted(recipe.rglob("*")):
        if src.is_symlink():
            raise ValueError(f"Unexpected recipe symlink: {src}")
        if src.is_file():
            rel = src.relative_to(recipe)
            safe = [part.lstrip(".") for part in rel.parts]
            dest = output / "upstream-umu-recipe" / Path(*safe)
            dest.parent.mkdir(parents=True, exist_ok=True)
            with dest.open("xb") as handle:
                handle.write(src.read_bytes())
            index[dest.relative_to(output).as_posix()] = hashlib.sha256(dest.read_bytes()).hexdigest()
    report = {
        "release_status": "NO-GO",
        "scope": "Private historical Flatpak evidence, not final THIRD_PARTY_NOTICES",
        "elf_occurrences": 253,
        "wheel_exact_matches": 230,
        "wheel_unmatched": 23,
        "qt_source_review_open": 235,
        "kerberos_family_candidates": 16,
        "external_or_unresolved_names": 79,
        "runtime_observations": 11,
        "notice_counts_by_scope": counts,
        "notice_occurrences_excluding_duplicate_umu_scope": sum(counts.values()) - counts["vendored"],
        "distinct_notice_digests": len({v for p, v in index.items() if "/original-notices/" in p}),
        "open": ["Qt security gate and exact corresponding source/LGPL requirements",
                 "UMU GPL and vendored dependency source obligations",
                 "Kerberos source-build equivalence and license applicability",
                 "libtorrent source and embedded third-party code; 23 unmatched wheel ELF occurrences",
                 "External Runtime and extensions: signatures, corresponding source and redistribution scope",
                 "GameUnfold owner license, signing and physical acceptance"],
        "limits": ["Qt evidence contains source candidates across formats and unshipped code",
                   "External components not assumed bundled; names do not prove loader resolution",
                   "Historical evidence does not establish compliance of future release"],
    }
    (output / "flatpak-license-evidence.json").write_text(json.dumps(report, indent=2, sort_keys=True) + "\n")
    (output / "evidence-index.json").write_text(json.dumps(index, indent=2, sort_keys=True) + "\n")
    print("PASS: private Flatpak evidence kit; 253 ELF occurrences reconciled")
    print("Original notice counts:", json.dumps(counts, sort_keys=True))
    print("Notice occurrences excluding duplicate UMU scope:", report["notice_occurrences_excluding_duplicate_umu_scope"])
    print("Distinct notice digests:", report["distinct_notice_digests"])
    print("NO-GO: release obligations remain open")


if __name__ == "__main__":
    main()
