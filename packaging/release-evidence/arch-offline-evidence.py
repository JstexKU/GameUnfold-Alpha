"""Reconcile previously verified Arch and Offline Base provenance reports."""
import json
import sys
from pathlib import Path


def main():
    arch, offline, output = map(Path, sys.argv[1:])
    a = json.loads((arch / "arch-provenance.json").read_text())
    b = json.loads((arch / "arch-direct.cdx.json").read_text())
    o = json.loads((offline / "offline-provenance.json").read_text())
    assert a["source_revision"] == "f13502b9ca24352cd49dc0794215c06045bae27b"
    assert o["inventory_source_revision"] == "4b6577546d276412ee40b289afdb74bb699c6b7e"
    assert o["snapshot"] == "2026/11/26"
    assert len(a["files"]) == 343 and len(b["components"]) == 17
    assert o["package_count"] == len(o["packages"]) == 322
    assert sum(p["size"] for p in o["packages"]) == o["total_bytes"] == 397300691
    packages = {p["name"]: p for p in o["packages"]}
    assert len(packages) == 322
    assert not o["missing_license_labels"]
    missing = sorted(p["name"] for p in packages.values() if not p["notice_path_candidates"])
    assert missing == o["without_package_local_notice_candidates"] and len(missing) == 124
    direct = []
    for component in b["components"]:
        props = {p["name"]: p["value"] for p in component["properties"]}
        name = component["name"]
        peer = packages.get(name)
        direct.append({"name": name, "arch_version": component["version"],
                       "role": props["gameunfold:dependency-role"],
                       "arch_license_label": props["gameunfold:distro-license-label"],
                       "snapshot_version": peer["version"] if peer else None,
                       "snapshot_licenses": peer["declared_licenses"] if peer else [],
                       "same_version": bool(peer and peer["version"] == component["version"])})
    result = {"arch_revision": a["source_revision"], "offline_revision": o["inventory_source_revision"],
              "snapshot": o["snapshot"], "direct_comparison": direct,
              "snapshot_packages": o["packages"], "without_local_notice": missing,
              "external_host_graphics": o["external_host_graphics"],
              "external_host_providers": o["external_host_providers"],
              "limits": ["Historical verified metadata, not fresh binary ELF inventory",
                         "No new signature verification, native advisory scan or license clearance",
                         "Version differences between CachyOS runner and Arch snapshot are not failures"]}
    output.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n")
    print("PASS: 17 Arch direct/build components, 322 snapshot packages, 124 without local notices")
    print("Direct components present in snapshot:", sum(x["snapshot_version"] is not None for x in direct))


if __name__ == "__main__":
    main()
