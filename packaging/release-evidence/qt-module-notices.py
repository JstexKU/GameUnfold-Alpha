"""Collect unmodified license candidates from hash-pinned upstream source archives."""
import hashlib
import json
import re
import sys
import tarfile
from pathlib import Path, PurePosixPath


def main():
    inputs, output = map(Path, sys.argv[1:])
    pins = json.loads((inputs / "module-pins.json").read_text())
    assert pins and all(re.fullmatch(r"qt[a-z0-9]+-everywhere-src-6\.12\.0\.tar\.xz", name) for name in pins)
    assert all(re.fullmatch(r"[0-9a-f]{64}", digest) for digest in pins.values())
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
    (output / "source-notices.json").write_text(json.dumps({"archives": report, "limits": ["Selected Qt module sources only; complete binary attribution pending", "Source candidates not verified corresponding build source or complete license set", "No redistribution clearance"]}, indent=2, sort_keys=True) + "\n")


if __name__ == "__main__":
    main()
