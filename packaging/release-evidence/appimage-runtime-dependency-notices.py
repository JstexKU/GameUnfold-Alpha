"""Extract original notice candidates from pinned Runtime dependency archives."""
import hashlib
import json
import re
import sys
import tarfile
from pathlib import Path, PurePosixPath

PINS = {
    "fuse-3.15.0.tar.xz": "70589cfd5e1cff7ccd6ac91c86c01be340b227285c5e200baa284e401eea2ca0",
    "squashfuse-0.5.2.tar.gz": "db0238c5981dabbd80ee09ae15387f390091668ca060a7bc38047912491443d3",
}


def main():
    inputs, output = map(Path, sys.argv[1:])
    report = {}
    for name, expected in PINS.items():
        path = inputs / name
        with path.open("rb") as handle:
            if hashlib.file_digest(handle, "sha256").hexdigest() != expected:
                raise ValueError(f"Archive hash mismatch: {name}")
        records = {}
        with tarfile.open(path, "r:*") as archive:
            for member in archive:
                rel = PurePosixPath(member.name)
                if rel.is_absolute() or ".." in rel.parts:
                    raise ValueError(f"Unsafe archive path: {rel}")
                if not member.isfile():
                    continue
                if not (re.match(r"(?i)^(license|copying|copyright|notice|authors|lgpl|gpl)(?:[._-]|$|[0-9])", rel.name)
                        or "LICENSES" in rel.parts):
                    continue
                if member.size > 8 * 1024 * 1024:
                    raise ValueError(f"Oversized notice: {rel}")
                handle = archive.extractfile(member)
                assert handle is not None
                with handle:
                    data = handle.read()
                dest = output / "original-notices" / name / str(rel)
                dest.parent.mkdir(parents=True, exist_ok=True)
                with dest.open("xb") as target:
                    target.write(data)
                records[str(rel)] = {"sha256": hashlib.sha256(data).hexdigest(), "bytes": len(data)}
        if not records:
            raise ValueError(f"No notice candidates: {name}")
        report[name] = {"archive_sha256": expected, "candidates": records}
        print("PASS:", name, len(records), "original notice candidates")
    (output / "runtime-dependency-notices.json").write_text(json.dumps({
        "archives": report,
        "limits": ["Exact archives pinned by upstream recipe, not proof of reproducible binary provenance",
                   "libfuse patch retained separately; static LGPL obligations and source delivery OPEN",
                   "No release clearance"],
    }, indent=2, sort_keys=True) + "\n")


if __name__ == "__main__":
    main()
