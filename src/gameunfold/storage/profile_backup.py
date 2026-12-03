"""Private library/settings backup and staged recovery, never live replacement."""
import argparse
import hashlib
import json
import os
import sqlite3
import stat
import tempfile
import time
from contextlib import closing, contextmanager
from pathlib import Path

from gameunfold.storage.database import SCHEMA_VERSION, check_integrity, check_schema
from gameunfold.storage.paths import Paths

DATABASES = (
    "library.sqlite3", "library.environment.sqlite3", "library.steam.sqlite3",
    "library.manual-metadata.sqlite3", "library.compat.sqlite3", "library.telemetry.sqlite3",
    "library.metadata.sqlite3",
)
FILES = {f"data/{name}" for name in DATABASES} | {"config/settings.ini"}
REQUIRED = "data/library.sqlite3"
MANIFEST = "profile-backup.json"
MAX_DB = 512 * 1024**2
MAX_SETTINGS = 4 * 1024**2
MAX_MANIFEST = 64 * 1024


def require(condition, message):
    if not condition:
        raise ValueError(message)


def regular(path):
    info = path.lstat()
    require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1, "Expected regular private file")
    return info


def unique_object(pairs):
    result = {}
    for key, value in pairs:
        require(key not in result, "Duplicate manifest key")
        result[key] = value
    return result


def limit(name):
    return MAX_SETTINGS if name == "config/settings.ini" else MAX_DB


def identity(info):
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns


def copy_file(source, destination, maximum):
    before = regular(source)
    require(before.st_size <= maximum, "File size limit exceeded")
    fd = os.open(source, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "rb") as handle, destination.open("xb") as target:
        require(identity(os.fstat(handle.fileno())) == identity(before), "Source changed")
        remaining = before.st_size
        while remaining:
            chunk = handle.read(min(1024**2, remaining))
            require(bool(chunk), "Source truncated")
            target.write(chunk)
            remaining -= len(chunk)
        require(not handle.read(1) and identity(os.fstat(handle.fileno())) == identity(before),
                "Source changed")
        target.flush()
        os.fsync(target.fileno())
    destination.chmod(0o600)


def entry(path, name):
    info = regular(path)
    require(info.st_size <= limit(name), "File size limit exceeded")
    with path.open("rb") as handle:
        digest = hashlib.file_digest(handle, "sha256").hexdigest()
    return {"name": name, "size": info.st_size, "sha256": digest}


def connect_readonly(path):
    regular(path)
    connection = sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True, timeout=1)
    try:
        connection.execute("PRAGMA query_only=ON")
        connection.execute("PRAGMA trusted_schema=OFF")
        return connection
    except BaseException:
        connection.close()
        raise


def check_database(path, name):
    with closing(connect_readonly(path)) as conn:
        check_integrity(conn)
        if name == REQUIRED:
            require(conn.execute("PRAGMA user_version").fetchone()[0] == SCHEMA_VERSION,
                    "Unsupported library schema version")
            check_schema(conn)


def snapshot_database(source, destination, name):
    require(regular(source).st_size <= MAX_DB, "Database size limit exceeded")
    deadline = time.monotonic() + 60

    def progress(_status, _remaining, _total):
        if time.monotonic() > deadline:
            raise TimeoutError("Database backup timed out; close other processes")
        if destination.stat().st_size > MAX_DB:
            raise ValueError("Database backup size limit exceeded")

    with closing(connect_readonly(source)) as conn:
        page_size = conn.execute("PRAGMA page_size").fetchone()[0]
        pages = conn.execute("PRAGMA page_count").fetchone()[0]
        require(pages * page_size <= MAX_DB, "Database size limit exceeded")
        with closing(sqlite3.connect(destination)) as output:
            conn.backup(output, pages=128, progress=progress, sleep=0.05)
            output.execute("PRAGMA journal_mode=DELETE")
    destination.chmod(0o600)
    check_database(destination, name)


@contextmanager
def staging(destination, protected=()):
    destination = Path(destination).absolute()
    require(not destination.exists() and not destination.is_symlink(), "Destination already exists")
    parent = destination.parent.resolve(strict=True)
    require(parent.is_dir(), "Destination parent must exist")
    actual = parent / destination.name
    require(all(not actual.is_relative_to(Path(p).resolve()) for p in protected),
            "Destination must be outside source profile")
    with tempfile.TemporaryDirectory(prefix=".gu-profile-", dir=parent) as temp:
        stage = Path(temp) / "profile"
        stage.mkdir(mode=0o700)
        for folder in ("config", "data"):
            (stage / folder).mkdir(mode=0o700)
        yield stage
        require(not actual.exists() and not actual.is_symlink(), "Destination appeared")
        stage.rename(actual)


def check_root(root):
    require(root.is_dir() and not root.is_symlink(), "Invalid backup directory")
    for folder in ("config", "data"):
        require((root / folder).is_dir() and not (root / folder).is_symlink(),
                "Invalid backup subdirectory")
    require({p.name for p in root.iterdir()} == {"config", "data", MANIFEST},
            "Unexpected backup root contents")


def manifest(root):
    path = root / MANIFEST
    info = regular(path)
    require(0 < info.st_size <= MAX_MANIFEST, "Invalid manifest size")
    data = json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=unique_object)
    require(set(data) == {"schema", "kind", "files"} and type(data["schema"]) is int
            and data["schema"] == 1 and data["kind"] == "private-library-settings",
            "Invalid backup manifest")
    require(isinstance(data["files"], list), "Invalid file inventory")
    names = set()
    for row in data["files"]:
        require(set(row) == {"name", "size", "sha256"}, "Invalid backup entry")
        name = row["name"]
        require(name in FILES and name not in names, "Unexpected or duplicate backup file")
        names.add(name)
        require(type(row["size"]) is int and 0 <= row["size"] <= limit(name),
                "Invalid backup size")
        digest = row["sha256"]
        require(isinstance(digest, str) and len(digest) == 64
                and all(c in "0123456789abcdef" for c in digest), "Invalid backup digest")
    require(REQUIRED in names, "Library missing")
    actual = {f"{folder}/{p.name}" for folder in ("config", "data")
              for p in (root / folder).iterdir()}
    require(actual == names, "Backup file inventory differs")
    return data


def verify(root):
    root = Path(root)
    check_root(root)
    data = manifest(root)
    for row in data["files"]:
        name = row["name"]
        require(entry(root / name, name) == row, "Backup file checksum mismatch")
        if name.startswith("data/"):
            check_database(root / name, name)
    # Checking SQLite may open journals on writable media; unexpected sidecars are refused.
    manifest(root)
    return data


def create(paths, destination):
    """Call only after closing all GameUnfold instances and other profile writers."""
    for folder in (paths.config, paths.data):
        require(not folder.is_symlink(), "Symlinked profile directory refused")
    with staging(destination, (paths.config, paths.data)) as stage:
        rows = []
        for name in sorted(FILES):
            folder, filename = name.split("/")
            source = getattr(paths, folder) / filename
            if not source.exists() and not source.is_symlink():
                require(name != REQUIRED, "Library database missing")
                continue
            if folder == "data":
                snapshot_database(source, stage / name, name)
            else:
                copy_file(source, stage / name, limit(name))
            rows.append(entry(stage / name, name))
        record = {"schema": 1, "kind": "private-library-settings", "files": rows}
        (stage / MANIFEST).write_text(json.dumps(record, indent=2, sort_keys=True) + "\n")
        (stage / MANIFEST).chmod(0o600)
        verify(stage)
    return len(rows)


def recover(source, destination, protected=(), *, transform=None):
    """Stage verified copies in a new directory; never replace the active profile."""
    source = Path(source).absolute()
    check_root(source)
    data = manifest(source)
    with staging(destination, (*protected, source)) as stage:
        for row in data["files"]:
            name = row["name"]
            copy_file(source / name, stage / name, limit(name))
            require(entry(stage / name, name) == row, "Backup file checksum mismatch")
        copy_file(source / MANIFEST, stage / MANIFEST, MAX_MANIFEST)
        require(verify(stage) == data, "Backup manifest changed")
        if transform is not None:
            transform(stage)
            verify(stage)
    return len(data["files"])


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    export = sub.add_parser("create", help="Export private library/settings after closing GameUnfold")
    export.add_argument("destination", type=Path)
    export.add_argument("--confirm-closed", action="store_true", required=True)
    check = sub.add_parser("verify")
    check.add_argument("source", type=Path)
    restore = sub.add_parser("stage")
    restore.add_argument("source", type=Path)
    restore.add_argument("destination", type=Path)
    args = parser.parse_args(argv)
    paths = Paths.discover()
    try:
        if args.command == "create":
            from gameunfold.storage.profile_restore import profile_lock

            with profile_lock(paths):
                count = create(paths, args.destination)
        elif args.command == "verify":
            count = len(verify(args.source)["files"])
        else:
            count = recover(args.source, args.destination, (paths.config, paths.data))
    except (OSError, ValueError, RuntimeError, sqlite3.Error) as error:
        # Do not log paths, SQL values, arguments or environment entries.
        parser.exit(1, f"Profile operation refused ({type(error).__name__}); check files and destination.\n")
    print(f"PASS: {count} private profile files; no live profile replacement")
    print("Contains private settings and launch environment. Keep local and protected.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
