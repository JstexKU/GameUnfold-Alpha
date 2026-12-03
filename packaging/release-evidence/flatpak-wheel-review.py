"""Reconcile historical Flatpak wheel pins with native inventory and Qt evidence."""
import json
import re
import sys
from pathlib import Path

PINS = {"setuptools": "84.2.1", "wheel": "0.48.0", "shiboken6": "6.12.0",
        "PySide6-Essentials": "6.12.0", "libtorrent": "2.0.16"}
QT_HASHES = {"PySide6-Essentials": "16f4b5e41daf49235ae048458243da9efe5f3d8040f9cc5aa454ce69893d3bd9",
             "shiboken6": "3bde565bb0890044b5c7f63808adddede5abc241e9395a2bfed61919884d6240"}


def main():
    root, output = map(Path, sys.argv[1:])
    inventory = json.loads((root / "native/inventory.json").read_text())
    qt = json.loads((root / "qt/qt-source-obligations.json").read_text())
    lock_path, = (root / "build").rglob("wheels-lock.json")
    lock = json.loads(lock_path.read_text())
    assert set(lock) == set(PINS)
    for name, entry in lock.items():
        assert entry["filename"].split("-")[1] == PINS[name]
        assert entry["url"].startswith("https://files.pythonhosted.org/")
        assert re.fullmatch(r"[a-f0-9]{64}", entry["digests"]["sha256"])
        if name in QT_HASHES:
            assert entry["digests"]["sha256"] == QT_HASHES[name]
        print("Wheel:", name, PINS[name], entry["filename"], entry["digests"]["sha256"])
    assert inventory["format"] == "flatpak" and len(inventory["elf"]) == 253
    rows = [r for r in qt["binary_source_candidates"] if r["format"] == "flatpak"]
    for row in rows:
        assert row["sha256"] == inventory["elf"][row["path"]]["sha256"]
    qt_paths = {r["path"] for r in rows}
    remainder = [{"path": p, "sha256": v["sha256"]} for p, v in inventory["elf"].items()
                 if p not in qt_paths]
    output.mkdir(parents=True, exist_ok=True)
    (output / "flatpak-wheel-review.json").write_text(json.dumps({
        "wheel_lock": lock, "qt_rows": rows, "remaining_native": remainder,
        "payload_notice_candidates": inventory["notice_candidates"],
        "limits": ["Historical wheel pins and Qt ELF hashes reconciled; wheel payload not yet compared",
                   "Exact wheel notices, libtorrent source and bundled native code require review",
                   "Freedesktop Python runtime is distinct from application wheels",
                   "No license clearance"],
    }, indent=2, sort_keys=True) + "\n")
    print("PASS: five historical wheel pins reconciled")
    print("Qt ELF occurrences:", len(rows), "Remaining ELF occurrences:", len(remainder))


if __name__ == "__main__":
    main()
