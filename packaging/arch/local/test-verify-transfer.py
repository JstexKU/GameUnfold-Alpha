"""Synthetic archive rejection cases; no package execution or network."""
import hashlib
import io
import runpy
import tarfile
import tempfile
from pathlib import Path

HELPERS = runpy.run_path(str(Path(__file__).with_name("verify-transfer.py")))
PREFIX = "fixture"


def reject(callback):
    try:
        callback()
    except ValueError:
        return
    raise AssertionError("Unexpected acceptance")


def trial(entries, destination):
    stream = io.BytesIO()
    with tarfile.open(fileobj=stream, mode="w") as archive:
        for name, kind, value in entries:
            member = tarfile.TarInfo(name)
            member.type = kind
            if kind == tarfile.REGTYPE:
                member.size = len(value)
                archive.addfile(member, io.BytesIO(value))
            else:
                member.linkname = value
                archive.addfile(member)
    stream.seek(0)
    return HELPERS["stage_tar"](stream, destination, PREFIX, {"install.sh": 32}, {})


def main():
    cases = [
        [("other/install.sh", tarfile.REGTYPE, b"x")],
        [(PREFIX + "/../escape", tarfile.REGTYPE, b"x")],
        [(PREFIX + "/install.sh", tarfile.SYMTYPE, "/etc/passwd")],
        [(PREFIX + "/install.sh", tarfile.LNKTYPE, "other")],
        [(PREFIX + "/install.sh", tarfile.FIFOTYPE, "")],
        [(PREFIX + "/install.sh", tarfile.REGTYPE, b"x" * 33)],
        [(PREFIX + "/install.sh", tarfile.REGTYPE, b"x"),
         (PREFIX + "/install.sh", tarfile.REGTYPE, b"y")],
        [],
    ]
    with tempfile.TemporaryDirectory() as temp:
        root = Path(temp)
        for index, entries in enumerate(cases):
            path = root / str(index)
            path.mkdir()
            reject(lambda entries=entries, path=path: trial(entries, path))
        assert not (root / "escape").exists()
        raw = root / "archive"
        raw.write_bytes(b"fixture")
        reject(lambda: HELPERS["copy_pinned"](raw, root / "copy", "0" * 64))
        sums = root / "SHA256SUMS"
        digest = hashlib.sha256(b"fixture").hexdigest()
        sums.write_text(f"{digest}  file\n")
        HELPERS["check_sums"](sums, {"file": digest})
        sums.write_text(f"{digest}  file\n{digest}  file\n")
        reject(lambda: HELPERS["check_sums"](sums, {"file": digest}))
        sums.write_text(f"{digest}  ../file\n")
        reject(lambda: HELPERS["check_sums"](sums, {"file": digest}))
    print("PASS: 11 synthetic archive, checksum and digest rejection cases")


if __name__ == "__main__":
    main()
