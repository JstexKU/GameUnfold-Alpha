"""Extract original notice candidates from pinned Runtime dependency archives."""
import hashlib
import json
import re
import sys
import tarfile
from pathlib import Path, PurePosixPath

PINS = {
    "musl-1.2.5.tar.gz": "7bb7f7833923cd69c7a1a9b8a5f1784bfd5289663eb6061dcd43d583e45987df8a68a1be05d75cc1c88a3f5b610653d1a70f4a9cff4d8f7fd41ae73ee058c17c",
    "zstd-1.5.6.tar.gz": "ca12dffd86618ca008e1ecc79056c1129cb4e61668bf13a3cd5b2fa5c93bc9c92c80f64c1870c68b9c20009d9b3a834eac70db72242d5106125a1c53cccf8de8",
    "zlib-1.3.1.tar.gz": "580677aad97093829090d4b605ac81c50327e74a6c2de0b85dd2e8525553f3ddde17556ea46f8f007f89e435493c9a20bc997d1ef1c1c2c23274528e3c46b94f",
    "mimalloc-2.1.7.tar.gz": "4e30976758015c76a146acc1bfc8501e2e5c61b81db77d253de0d58a8edef987669243f232210667b32ef8da3a33286642acb56ba526fd24c4ba925b44403730"
}


def main():
    inputs, output = map(Path, sys.argv[1:])
    report = {}
    for name, expected in PINS.items():
        path = inputs / name
        with path.open("rb") as handle:
            if hashlib.file_digest(handle, "sha512").hexdigest() != expected:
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
        report[name] = {"archive_sha512": expected, "candidates": records}
        print("PASS:", name, len(records), "original notice candidates")
    (output / "runtime-alpine-notices.json").write_text(json.dumps({
        "archives": report,
        "limits": ["Historical Alpine 3.21 source candidates; actual binary package revisions unverified",
                   "Alpine patches and actual linked code require separate review; no corresponding-source proof",
                   "No release clearance"],
    }, indent=2, sort_keys=True) + "\n")


if __name__ == "__main__":
    main()
