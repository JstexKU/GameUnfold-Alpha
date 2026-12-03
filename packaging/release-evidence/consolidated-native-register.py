"""Consolidate hash-verified native inventories without rebuilding packages."""
import json
import sys
from pathlib import Path


def main():
    root, output = map(Path, sys.argv[1:])
    expected = {
        "deb": (235, 77, 0, "f7a0eb43df244c48c5664dc5a6e55514000c46d5"),
        "rpm": (235, 77, 0, "ea3c4c9de72a53a7e9270dec1e1441491b537e7e"),
        "appimage": (376, 44, 1, "d633177c6237a8c40a120f71f03da0481566cee9"),
        "flatpak": (253, 79, 24, "d633177c6237a8c40a120f71f03da0481566cee9"),
    }
    formats, external, binaries = {}, {}, {}
    for target, (elf_count, needs_count, notices_count, revision) in expected.items():
        data = json.loads((root / target / "inventory.json").read_text())
        assert data["format"] == target and data["source_revision"] == revision
        assert (len(data["elf"]), len(data["external_or_unresolved"]), len(data["notice_candidates"])) == (elf_count, needs_count, notices_count)
        formats[target] = data
        for name in data["external_or_unresolved"]:
            external.setdefault(name, []).append(target)
        for path, info in data["elf"].items():
            binaries.setdefault(info["sha256"], []).append({"format": target, "path": path})
    runtime = json.loads((root / "appimage/runtime-boundary.json").read_text())
    assert runtime["offset"] == 944632 and not runtime["exact_upstream_match"]
    arch = json.loads((root / "arch-offline/inventory.json").read_text())
    assert len(arch["direct_comparison"]) == 17 and len(arch["snapshot_packages"]) == 322
    assert len(arch["without_local_notice"]) == 124
    assert formats["flatpak"]["umu_zipapp"]["members"]
    result = {
        "formats": formats, "arch_offline": arch, "appimage_runtime": runtime,
        "external_name_index": external, "elf_sha256_index": binaries,
        "open_findings": [
            "Qt 6.12.0 CVE-2026-116337 patch not verified",
            "AppImage embedded runtime prefix differs from upstream input",
            "DEB/RPM zero filename-based notice candidates",
            "AppImage one filename-based notice candidate",
            "Offline Base 124 packages without local notice candidates",
            "Exact native component versions, ownership, license texts and source delivery incomplete",
            "UMU zipapp transitive licensing review incomplete",
            "Owner license and production signing decisions pending",
        ],
        "limits": ["Historical different revisions; not a single release candidate",
                   "ELF SHA256 groups are identical bytes, not component identities",
                   "External names are not proven missing libraries or resolved runtime paths",
                   "Arch/Offline metadata only; not complete ELF or native advisory audit",
                   "Not a complete SBOM or redistribution clearance"],
    }
    output.mkdir(parents=True, exist_ok=True)
    (output / "native-register.json").write_text(json.dumps(result, indent=2, sort_keys=True) + "\n")
    print("PASS: four ELF inventories and two historical Arch scopes reconciled")
    print("ELF file occurrences:", sum(len(d["elf"]) for d in formats.values()))
    print("Distinct ELF digests:", len(binaries))
    print("Distinct external or unresolved names:", len(external))
    print("Open findings:", len(result["open_findings"]))


if __name__ == "__main__":
    main()
