"""Collect unmodified license candidates from hash-pinned upstream source archives."""
import hashlib
import json
import re
import sys
import tarfile
from pathlib import Path, PurePosixPath


def main():
    inputs, output = map(Path, sys.argv[1:])
    pins = {
        "pyside-setup-everywhere-src-6.12.0.tar.xz": "099c1a597cf33c1b000e11cf68a0b82d216fb802bf81726efc720394f10c7751",
        "qtbase-everywhere-src-6.12.0.tar.xz": "a951bd163c7b80fc6b8c88d7668fb56abf91c152373e13c10666763238131307",
    }
    report = {}
    for name, expected in pins.items():
        path = inputs / name
        with path.open("rb") as handle:
            assert hashlib.file_digest(handle, "sha256").hexdigest() == expected
        records = {}
        with tarfile.open(path, "r:xz") as archive:
            for member in archive:
                rel = PurePosixPath(member.name)
                if rel.is_absolute() or ".." in rel.parts:
                    raise ValueError("Unsafe archive path")
                if not member.isfile():
                    continue
                if not (re.match(r"(?i)^(license|copying|notice|copyright)(?:[._-]|$)", rel.name)
                        or "LICENSES" in rel.parts or rel.name.endswith(".qt_attribution.json")
                        or rel.name == "qt_attribution.json"):
                    continue
                if member.size > 8 * 1024 * 1024:
                    raise ValueError(f"Unexpected notice size: {rel}")
                handle = archive.extractfile(member)
                assert handle is not None
                with handle:
                    data = handle.read()
                dest = output / name.removesuffix(".tar.xz") / str(rel)
                dest.parent.mkdir(parents=True, exist_ok=True)
                with dest.open("xb") as target:
                    target.write(data)
                records[str(rel)] = {"sha256": hashlib.sha256(data).hexdigest(), "bytes": len(data)}
        assert records
        report[name] = {"archive_sha256": expected, "candidates": records}
        print("PASS:", name, len(records), "unmodified source notice candidates")
    (output / "source-notices.json").write_text(json.dumps({"archives": report, "limits": ["PySide and QtBase only; other Qt modules pending", "Source candidates not verified corresponding build source or complete license set", "No redistribution clearance"]}, indent=2, sort_keys=True) + "\n")


if __name__ == "__main__":
    main()
