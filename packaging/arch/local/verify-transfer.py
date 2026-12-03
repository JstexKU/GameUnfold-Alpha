"""Verify and stage a trusted Offline Base transfer without executing its contents."""
import argparse
import hashlib
import re
import runpy
import stat
import subprocess
import tarfile
import tempfile
from pathlib import Path

HELPERS = runpy.run_path(str(Path(__file__).resolve().parents[1] / "offline/upstream-lock.py"))
MAX_ARCHIVE = 1024 * 1024 * 1024
MAX_TEXT = 2 * 1024 * 1024
MAX_OTHER = 64 * 1024 * 1024
HEX = re.compile(r"[a-f0-9]{64}")
LINKS = {"repository/gameunfold-offline.db": "gameunfold-offline.db.tar.gz",
         "repository/gameunfold-offline.files": "gameunfold-offline.files.tar.gz"}
MANIFEST_FILES = ("snapshot.txt", "bundle-dependencies.txt", "bundle-sizes.txt", "bundle-total.txt",
                  "required-host-providers.txt", "host-graphics-packages.txt", "verified-packages.txt",
                  "repository-report.txt", "application-report.txt")


def require(condition, message):
    if not condition:
        raise ValueError(message)


def expected_files(lock, version):
    app = f"application/gameunfold-{version}-1-x86_64.pkg.tar.zst"
    files = {app: MAX_OTHER, "application/SHA256SUMS": MAX_TEXT,
             "application/source-revision.txt": MAX_TEXT, "application/python-abi.txt": MAX_TEXT,
             "repository/SHA256SUMS": MAX_TEXT, "repository/gameunfold-offline.db.tar.gz": MAX_OTHER,
             "repository/gameunfold-offline.files.tar.gz": MAX_OTHER,
             "install.sh": MAX_TEXT, "preflight.sh": MAX_TEXT, "INSTALL.md": MAX_TEXT,
             "SHA256SUMS": MAX_TEXT}
    files.update({f"manifest/{name}": MAX_TEXT for name in MANIFEST_FILES})
    locked = {}
    for row in lock["packages"]:
        name = "repository/" + row["url"].rsplit("/", 1)[-1]
        files[name] = row["size"]
        files[name + ".sig"] = 64 * 1024
        locked[name] = (row["sha256"], row["size"])
        locked[name + ".sig"] = (row["signature_sha256"], None)
    return app, files, locked


def stage_tar(stream, destination, prefix, files, locked):
    directories = {"", "application", "repository", "manifest"}
    seen, hashes, links = set(), {}, set()
    total = 0
    with tarfile.open(fileobj=stream, mode="r|") as archive:
        for member in archive:
            name = member.name.rstrip("/") if member.isdir() else member.name
            require(name == prefix or name.startswith(prefix + "/"), "Wrong archive root")
            relative = name[len(prefix):].removeprefix("/")
            require(relative not in seen, f"Duplicate archive entry: {relative}")
            seen.add(relative)
            if member.isdir():
                require(relative in directories, f"Unexpected directory: {relative}")
                continue
            if member.issym():
                require(relative in LINKS and member.linkname == LINKS[relative],
                        f"Unexpected symlink: {relative}")
                links.add(relative)
                continue
            require(member.isfile() and relative in files, f"Unexpected archive member: {relative}")
            require(0 < member.size <= files[relative], f"Invalid member size: {relative}")
            total += member.size
            require(total <= MAX_ARCHIVE, "Expanded file limit exceeded")
            handle = archive.extractfile(member)
            require(handle is not None, "Missing regular file contents")
            digest = hashlib.sha256()
            count = 0
            with handle, (destination / relative).open("xb") as target:
                while chunk := handle.read(1024 * 1024):
                    count += len(chunk)
                    require(count <= member.size, "Member size exceeded")
                    digest.update(chunk)
                    target.write(chunk)
            require(count == member.size, f"Truncated file: {relative}")
            hashes[relative] = digest.hexdigest()
            if relative in locked:
                expected, size = locked[relative]
                require(hashes[relative] == expected and (size is None or size == count),
                        f"Locked package or signature mismatch: {relative}")
    require(set(hashes) == files.keys() and links == LINKS.keys(), "Missing required archive entries")
    require(directories <= seen, "Missing archive directory entries")
    return hashes


def check_sums(path, expected, *, root=False):
    actual = {}
    for line in path.read_text().splitlines():
        match = re.fullmatch(r"([a-f0-9]{64})  (.+)", line)
        require(match is not None, "Invalid checksum line")
        digest, name = match.groups()
        if root:
            require(name.startswith("./"), "Invalid root checksum path")
            name = name[2:]
        require(name not in actual, "Duplicate checksum entry")
        actual[name] = digest
    require(actual == expected, f"Checksum inventory mismatch: {path.name}")


def copy_pinned(archive, target, pin):
    require(bool(HEX.fullmatch(pin)), "Independent archive SHA256 required")
    require(stat.S_ISREG(archive.lstat().st_mode), "Archive must be a regular file")
    digest = hashlib.sha256()
    count = 0
    with archive.open("rb") as source, target.open("xb") as output:
        while chunk := source.read(1024 * 1024):
            count += len(chunk)
            require(count <= MAX_ARCHIVE, "Archive size limit exceeded")
            digest.update(chunk)
            output.write(chunk)
    require(count > 0 and digest.hexdigest() == pin, "Archive SHA256 mismatch")


def verify(archive, archive_pin, lock_path, lock_pin, revision, version, output):
    require(bool(re.fullmatch(r"[a-f0-9]{40}", revision)), "Independent revision required")
    require(bool(re.fullmatch(r"[0-9]+(?:[.][0-9]+)+", version)), "Invalid version")
    require(not output.exists() and not output.is_symlink(), "Output must not exist")
    require(output.parent.is_dir(), "Output parent missing")
    lock = HELPERS["read_lock"](lock_path, lock_pin)
    app, files, locked = expected_files(lock, version)
    prefix = "GameUnfold-Arch-Offline-Base-development-" + revision[:12]
    with tempfile.TemporaryDirectory(prefix=".gu-transfer-", dir=output.parent) as temp:
        work = Path(temp)
        copied = work / "archive.tar.zst"
        copy_pinned(archive, copied, archive_pin)
        stage = work / "bundle"
        stage.mkdir(mode=0o700)
        for directory in ("application", "repository", "manifest"):
            (stage / directory).mkdir(mode=0o700)
        with subprocess.Popen(["zstd", "-q", "-d", "-c", "--", str(copied)],
                              stdout=subprocess.PIPE) as process:
            try:
                require(process.stdout is not None, "Missing decoder output")
                hashes = stage_tar(process.stdout, stage, prefix, files, locked)
                tail = process.stdout.read(MAX_TEXT + 1)
                require(len(tail) <= MAX_TEXT and not any(tail), "Unexpected trailing archive bytes")
                require(process.wait(timeout=30) == 0, "Zstd decode failed")
            finally:
                if process.poll() is None:
                    process.kill()
                    process.wait()
        check_sums(stage / "SHA256SUMS", {n: h for n, h in hashes.items() if n != "SHA256SUMS"},
                   root=True)
        for directory in ("application", "repository"):
            check_sums(stage / directory / "SHA256SUMS",
                       {n.split("/", 1)[1]: h for n, h in hashes.items()
                        if n.startswith(directory + "/") and n != directory + "/SHA256SUMS"})
        require((stage / "application/source-revision.txt").read_text().strip() == revision,
                "Application revision mismatch")
        python = next(row["version"] for row in lock["packages"] if row["name"] == "python")
        abi = re.match(r"(?:[0-9]+:)?([0-9]+[.][0-9]+)[.]", python)
        require(abi is not None and (stage / "application/python-abi.txt").read_text().strip()
                == abi[1], "Snapshot Python ABI mismatch")
        HELPERS["match"](lock, stage / "manifest", True)
        for name, target in LINKS.items():
            (stage / name).symlink_to(target)
        require(not output.exists() and not output.is_symlink(), "Output appeared during verification")
        stage.rename(output)
    print("PASS: verified and staged", len(locked) // 2, "locked packages and signatures")
    print("Application SHA256:", hashes[app])
    print("Development archive is unsigned; no installation or publication authorized")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--archive-sha256", required=True)
    parser.add_argument("--lock", type=Path, required=True)
    parser.add_argument("--lock-sha256", required=True)
    parser.add_argument("--revision", required=True)
    parser.add_argument("--version", required=True)
    args = parser.parse_args()
    verify(args.archive, args.archive_sha256, args.lock, args.lock_sha256,
           args.revision, args.version, args.output)


if __name__ == "__main__":
    main()
