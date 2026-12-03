"""Aggregate verified historical Arch and Offline Base license evidence."""
import hashlib
import json
import shutil
import sys
from pathlib import Path


def main():
    root, output = map(Path, sys.argv[1:])

    def read(scope, name):
        return json.loads((root / scope / name).read_text())

    prov = read("provenance", "offline-provenance.json")
    arch = read("arch", "arch-provenance.json")
    original = read("original", "offline-original-notices.json")
    common = read("common", "offline-common-license-review.json")
    missing = read("missing", "offline-missing-notice-review.json")
    native = read("native", "offline-native-review.json")
    direct = read("direct", "arch-direct-license-review.json")
    packages = {p["name"]: p for p in prov["packages"]}
    assert len(packages) == 322
    assert prov["snapshot"] == original["snapshot"] == native["snapshot"] == common["snapshot"] == missing["snapshot"] == "2026/11/26"
    assert set(packages) == set(original["packages"]) == set(native["packages"])
    for name, p in packages.items():
        a = original["packages"][name]
        n = native["packages"][name]
        assert a["archive_sha256"] == n["archive_sha256"] == p["sha256"]
        assert a["signature_sha256"] == p["signature_sha256"]
        assert a["version"] == n["version"] == p["version"]
        assert a["declared_licenses"] == n["declared_licenses"] == p["declared_licenses"]
        assert n["metadata"][".BUILDINFO"]["pkgbuild_sha256sum"]
        for path, digest in a["notices"].items():
            rel = Path(path)
            assert not rel.is_absolute() and ".." not in rel.parts
            assert hashlib.sha256((root / "original/original-notices" / name / rel).read_bytes()).hexdigest() == digest
    assert native["elf_occurrences"] == 2864 and native["distinct_elf_digests"] == 2863
    assert sum(len(p["elf"]) for p in native["packages"].values()) == 2864
    assert sum(bool(p["elf"]) for p in native["packages"].values()) == 287
    assert len(common["links"]) == 26
    assert sum(r["status"] == "EXACT_NOTICE_TARGET" for r in common["links"]) == 3
    assert missing["status_counts"] == {"OPEN_NOTICE_LINKS": 22, "OPEN_NO_LOCAL_NOTICE": 124}
    assert {r["package"] for r in missing["rows"]} == {n for n, p in original["packages"].items() if not p["notices"]}
    assert len(arch["files"]) == 343
    assert direct["package_sha256"] == arch["package_sha256"]
    assert len(direct["rows"]) == 17
    assert sum(r["snapshot_version"] is not None for r in direct["rows"]) == 8
    assert not any(r["same_version"] for r in direct["rows"])
    output.mkdir(parents=True, exist_ok=True)
    index = {}
    for scope in ("provenance", "arch", "original", "common", "missing", "native", "direct"):
        for src in sorted((root / scope).rglob("*")):
            if src.is_symlink():
                raise ValueError(f"Unexpected symlink: {src}")
            if not src.is_file():
                continue
            dest = output / "evidence" / scope / src.relative_to(root / scope)
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(src, dest)
            with dest.open("rb") as handle:
                index[dest.relative_to(output).as_posix()] = hashlib.file_digest(handle, "sha256").hexdigest()
    notice_digests = [v for p, v in index.items() if p.startswith("evidence/original/original-notices/")]
    assert len(notice_digests) == 286
    report = {
        "release_status": "NO-GO",
        "scope": "Private historical Arch and Offline Base evidence, not final redistribution notices",
        "snapshot": prov["snapshot"], "packages": 322, "archive_bytes": prov["total_bytes"],
        "regular_notice_occurrences": len(notice_digests), "distinct_notice_digests": len(set(notice_digests)),
        "packages_without_regular_notices": 146, "unresolved_notice_links": 23,
        "elf_occurrences": 2864, "distinct_elf_digests": 2863, "pkgbuild_hashes": 322,
        "arch_direct_components": 17, "arch_snapshot_version_matches": 0,
        "open": ["Exact corresponding source and recipes for all distributed packages",
                 "Missing and unresolved notices, common license applicability",
                 "Embedded third-party code and static archives",
                 "External host graphics and runtime dependencies",
                 "GameUnfold owner license, security, signing and physical acceptance"],
        "limits": ["Historical package/signature hashes, not a new signature trust decision",
                   "Arch dependencies are external system packages, not necessarily shipped",
                   "Offline dependency snapshot is not the final complete Offline Base artifact",
                   "No redistribution clearance"],
    }
    (output / "offline-license-evidence.json").write_text(json.dumps(report, indent=2, sort_keys=True) + "\n")
    (output / "evidence-index.json").write_text(json.dumps(index, indent=2, sort_keys=True) + "\n")
    print("PASS: private Arch Offline evidence kit; 322 snapshot packages reconciled")
    print("Regular notice occurrences:", len(notice_digests))
    print("Distinct notice digests:", len(set(notice_digests)))
    print("NO-GO: release obligations remain open")


if __name__ == "__main__":
    main()
