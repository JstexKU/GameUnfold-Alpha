"""Bridge historical artifact inventories to explicit source-delivery review queues."""
import json
import re
import sys
from pathlib import Path


def main():
    root, output = map(Path, sys.argv[1:])
    native = json.loads((root / "native/native-register.json").read_text())
    offline_root = root / "offline/evidence"
    offline = json.loads((offline_root / "native/offline-native-review.json").read_text())
    arch = json.loads((offline_root / "arch/arch-provenance.json").read_text())
    direct = json.loads((offline_root / "direct/arch-direct-license-review.json").read_text())
    expected = {"deb": 235, "rpm": 235, "appimage": 376, "flatpak": 253}
    queues = {}
    for fmt, count in expected.items():
        data = native["formats"][fmt]
        assert len(data["elf"]) == count
        assert re.fullmatch(r"[a-f0-9]{64}", data["package_sha256"])
        rows = [{"path": path, "sha256": info["sha256"],
                 "component_identity": None, "source_identity": None,
                 "review_status": "OPEN"}
                for path, info in sorted(data["elf"].items())]
        assert all(re.fullmatch(r"[a-f0-9]{64}", r["sha256"]) for r in rows)
        queues[fmt] = {"revision": data["source_revision"],
                       "binary_sha256": data["package_sha256"],
                       "native_occurrences": rows,
                       "external_or_unresolved": data["external_or_unresolved"],
                       "review_status": "OPEN"}
    assert len(arch["files"]) == 343 and len(direct["rows"]) == 17
    queues["arch"] = {"revision": arch["source_revision"],
                      "binary_sha256": arch["package_sha256"],
                      "payload_file_hashes": arch["files"],
                      "external_direct_build_candidates": direct["rows"],
                      "review_status": "OPEN"}
    packages = offline["packages"]
    assert len(packages) == 322
    assert sum(len(p["elf"]) for p in packages.values()) == 2864
    queues["offline"] = {"revision": native["arch_offline"]["offline_revision"],
                         "binary_sha256": None, "snapshot": offline["snapshot"],
                         "packages": packages, "review_status": "OPEN"}
    # A missing full Offline Base artifact hash is not substituted with a dependency hash.
    output.mkdir(parents=True, exist_ok=True)
    for fmt, queue in queues.items():
        record = {"schema": 1, "format": fmt, "release_status": "NO-GO",
                  "purpose": "Historical source-delivery review input, not approved component inventory",
                  **queue}
        (output / f"{fmt}-source-review-input.json").write_text(
            json.dumps(record, indent=2, sort_keys=True) + "\n")
        print("Review input:", fmt, "OPEN")
    print("PASS: six historical format review inputs")
    print("Native ELF occurrences across four application formats:", sum(expected.values()))
    print("Offline package ELF occurrences:", offline["elf_occurrences"])
    print("NO-GO: component identities, exact sources and final candidate remain unverified")


if __name__ == "__main__":
    main()
