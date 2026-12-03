"""Reconcile historical Flatpak runtime observations with the application inventory."""
import json
import re
import sys
from pathlib import Path


def main():
    source, inventory, wheels, output = map(Path, sys.argv[1:])
    observed = json.loads(source.read_text())
    native = json.loads(inventory.read_text())
    wheel = json.loads(wheels.read_text())
    assert native["source_revision"] == observed["source_revision"]
    assert native["format"] == "flatpak" and len(native["elf"]) == 253
    rows = observed["records"]
    assert len({(r["name"], r["commit"]) for r in rows}) == len(rows)
    assert all(re.fullmatch(r"[a-f0-9]{64}", r["commit"]) for r in rows)
    assert len(wheel["native_matches"]) == 253
    assert {r["path"]: r["sha256"] for r in wheel["native_matches"]} == {
        p: v["sha256"] for p, v in native["elf"].items()}
    assert len(native["external_or_unresolved"]) == 79
    report = {
        "historical_runtime": observed,
        "external_or_unresolved_names": native["external_or_unresolved"],
        "wheel_unmatched": [r for r in wheel["native_matches"] if not r["wheel_matches"]],
        "scope": "External dependency review queue, not loader or license resolution",
        "release_status": "NO-GO",
    }
    output.mkdir(parents=True, exist_ok=True)
    (output / "flatpak-runtime-review.json").write_text(json.dumps(report, indent=2, sort_keys=True) + "\n")
    print("PASS: historical runtime and application evidence reconciled")
    print("Runtime/SDK/extension observations:", len(rows))
    print("External or unresolved names:", len(native["external_or_unresolved"]))
    print("Unmatched wheel ELF occurrences:", len(report["wheel_unmatched"]))


if __name__ == "__main__":
    main()
