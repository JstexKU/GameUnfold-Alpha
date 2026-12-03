"""Reconcile direct Arch package dependencies against historical offline evidence."""
import json
import sys
from pathlib import Path


def main():
    root, output = map(Path, sys.argv[1:])
    arch = json.loads((root / "arch/arch-provenance.json").read_text())
    bom = json.loads((root / "arch/arch-direct.cdx.json").read_text())
    native = json.loads((root / "native/offline-native-review.json").read_text())
    notices = json.loads((root / "notices/offline-original-notices.json").read_text())
    assert len(arch["files"]) == 343
    assert len(bom["components"]) == 17
    assert len(native["packages"]) == len(notices["packages"]) == 322
    rows = []
    for component in bom["components"]:
        name = component["name"]
        props = {p["name"]: p["value"] for p in component["properties"]}
        peer = native["packages"].get(name)
        notice = notices["packages"].get(name)
        if peer:
            assert notice and peer["archive_sha256"] == notice["archive_sha256"]
        same = bool(peer and peer["version"] == component["version"])
        rows.append({
            "name": name, "arch_version": component["version"],
            "role": props["gameunfold:dependency-role"], "scope": component["scope"],
            "architecture": props["gameunfold:architecture"],
            "arch_license_label": props["gameunfold:distro-license-label"],
            "snapshot_version": peer["version"] if peer else None,
            "snapshot_archive_sha256": peer["archive_sha256"] if peer else None,
            "snapshot_notice_count": len(notice["notices"]) if notice else 0,
            "snapshot_elf_count": len(peer["elf"]) if peer else 0,
            "same_version": same,
            "status": "VERSION_MATCH_BYTES_UNVERIFIED" if same else
                      "OPEN_VERSION_DIFFERS" if peer else "EXTERNAL_NOT_IN_SNAPSHOT",
        })
    output.mkdir(parents=True, exist_ok=True)
    (output / "arch-direct-license-review.json").write_text(json.dumps({
        "source_revision": arch["source_revision"], "package_sha256": arch["package_sha256"],
        "declared_package_licenses": arch["package_declared_licenses"],
        "missing_optional_dependencies": arch["missing_optional_dependencies"],
        "rows": rows,
        "limits": ["Native Arch dependencies are external system packages, not bundled application files",
                   "Matching versions do not establish matching Arch and CachyOS package bytes",
                   "Build-only and optional runtime dependencies retain distinct roles",
                   "Owner license and exact source obligations remain OPEN"],
    }, indent=2, sort_keys=True) + "\n")
    print("PASS: reconciled 17 historical Arch direct/build components")
    print("Present in offline snapshot:", sum(r["snapshot_version"] is not None for r in rows))
    print("Matching versions:", sum(r["same_version"] for r in rows))
    print("Build-only components:", sum(r["role"] == "build" for r in rows))
    print("Missing optional dependencies:", len(arch["missing_optional_dependencies"]))


if __name__ == "__main__":
    main()
