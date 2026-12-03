"""Offline profile replacement with a persistent rollback journal and cooperative lock."""
import argparse
import fcntl
import hashlib
import json
import os
import sqlite3
import stat
import tempfile
from contextlib import contextmanager
from pathlib import Path

from PySide6.QtCore import QSettings

from gameunfold.storage import profile_backup as backup
from gameunfold.storage.paths import Paths

PENDING = ".profile-restore-pending"
LOCK = ".profile-operation.lock"


def require(condition, message):
    if not condition:
        raise ValueError(message)


def sync_dir(path):
    fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def check_directories(paths):
    for directory in (paths.config, paths.data):
        info = directory.lstat()
        require(stat.S_ISDIR(info.st_mode) and info.st_uid == os.geteuid()
                and not info.st_mode & 0o022, "Profile directory is not private")
    require(paths.config.resolve() != paths.data.resolve(), "Overlapping profile directories")


@contextmanager
def profile_lock(paths, *, allow_pending=False):
    """Hold for the entire launcher session or closed-profile operation."""
    check_directories(paths)
    fd = os.open(paths.data / LOCK, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW | os.O_NONBLOCK, 0o600)
    try:
        info = os.fstat(fd)
        require(stat.S_ISREG(info.st_mode) and info.st_uid == os.geteuid()
                and info.st_nlink == 1 and not info.st_mode & 0o077, "Unsafe profile lock")
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        pending = paths.data / PENDING
        require(allow_pending or not (pending.exists() or pending.is_symlink()),
                "Unfinished profile restoration; rollback required")
        yield
    finally:
        os.close(fd)


def file_path(paths, name):
    folder, filename = name.split("/")
    return getattr(paths, folder) / filename


def check_live(paths):
    check_directories(paths)
    for name in backup.FILES:
        path = file_path(paths, name)
        if path.exists() or path.is_symlink():
            backup.regular(path)
        if name.startswith("data/"):
            for suffix in ("-wal", "-shm", "-journal"):
                sidecar = path.with_name(path.name + suffix)
                require(not sidecar.exists() and not sidecar.is_symlink(),
                        "SQLite sidecar present; close writers and resolve before restoring")


def manifest_pin(source):
    source = Path(source)
    backup.verify(source)
    return hashlib.sha256((source / backup.MANIFEST).read_bytes()).hexdigest()


def reset_trust(stage):
    path = stage / "config/settings.ini"
    if not path.exists():
        return
    settings = QSettings(str(path), QSettings.Format.IniFormat)
    settings.setFallbacksEnabled(False)
    settings.sync()
    require(settings.status() == QSettings.Status.NoError, "Invalid settings file")
    settings.remove("launch/trusted")
    settings.sync()
    require(settings.status() == QSettings.Status.NoError
            and not any(k == "launch/trusted" or k.startswith("launch/trusted/")
                        for k in settings.allKeys()), "Could not reset launch trust")
    del settings
    path.chmod(0o600)
    with path.open("rb") as handle:
        os.fsync(handle.fileno())
    record = backup.manifest(stage)
    record["files"] = [backup.entry(path, row["name"]) if row["name"] == "config/settings.ini"
                       else row for row in record["files"]]
    (stage / backup.MANIFEST).write_text(json.dumps(record, indent=2, sort_keys=True) + "\n")
    backup.verify(stage)


def sync_backup(root):
    for row in backup.manifest(root)["files"]:
        with (root / row["name"]).open("rb") as handle:
            os.fsync(handle.fileno())
    with (root / backup.MANIFEST).open("rb") as handle:
        os.fsync(handle.fileno())
    for directory in (root / "config", root / "data", root):
        sync_dir(directory)


def replace_one(paths, source, name, expected):
    target = file_path(paths, name)
    if target.exists() or target.is_symlink():
        backup.regular(target)
    if expected is None:
        target.unlink(missing_ok=True)
    else:
        with tempfile.TemporaryDirectory(prefix=".gu-restore-file-", dir=target.parent) as temp:
            staged = Path(temp) / "file"
            backup.copy_file(source / name, staged, backup.limit(name))
            require(backup.entry(staged, name) == expected, "Restore source changed")
            os.replace(staged, target)
    sync_dir(target.parent)


def install(paths, source):
    record = backup.verify(source)
    check_live(paths)
    expected = {row["name"]: row for row in record["files"]}
    for name in sorted(backup.FILES):
        replace_one(paths, source, name, expected.get(name))
    for name in backup.FILES:
        target = file_path(paths, name)
        if name in expected:
            require(backup.entry(target, name) == expected[name], "Restored file mismatch")
        else:
            require(not target.exists() and not target.is_symlink(), "Unexpected restored file")
    check_live(paths)


def retire(paths):
    pending = paths.data / PENDING
    # Rename the journal out of its blocking name before removing its contents.
    with tempfile.TemporaryDirectory(prefix=".gu-restore-finished-", dir=paths.data) as temp:
        retired = Path(temp) / "journal"
        pending.rename(retired)
        sync_dir(paths.data)


def rollback_locked(paths):
    pending = paths.data / PENDING
    require(pending.is_dir() and not pending.is_symlink(), "No valid recovery journal")
    original = pending / "original"
    backup.verify(original)
    install(paths, original)
    retire(paths)


def restore_locked(paths, source, safety, pin):
    """Caller holds profile_lock and has stopped all profile writers."""
    source, safety = Path(source).absolute(), Path(safety).absolute()
    check_live(paths)
    require(manifest_pin(source) == pin, "Backup changed since review")
    pending = paths.data / PENDING
    require(not pending.exists() and not pending.is_symlink(), "Recovery journal already exists")
    require(not safety.resolve().is_relative_to(source.resolve()), "Safety backup inside source")
    backup.create(paths, safety)
    # Prepare a complete rollback copy and verified replacement before changing anything.
    with tempfile.TemporaryDirectory(prefix=".gu-restore-prepare-", dir=paths.data) as temp:
        work = Path(temp) / "journal"
        work.mkdir(mode=0o700)
        backup.recover(safety, work / "original")
        backup.recover(source, work / "incoming")
        require(manifest_pin(work / "incoming") == pin, "Backup changed during staging")
        reset_trust(work / "incoming")
        sync_backup(work / "original")
        sync_backup(work / "incoming")
        sync_dir(work)
        check_live(paths)
        work.rename(pending)
        sync_dir(paths.data)
    try:
        install(paths, pending / "incoming")
    except Exception:
        # Keep the journal if rollback itself fails. Startup will refuse to open databases.
        rollback_locked(paths)
        raise
    count = len(backup.manifest(pending / "incoming")["files"])
    retire(paths)
    return count


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)
    rollback = sub.add_parser("rollback", help="Recover the original profile after interrupted restore")
    rollback.add_argument("--confirm-closed", required=True, action="store_true")
    args = parser.parse_args(argv)
    paths = Paths.discover()
    try:
        if args.action == "rollback":
            with profile_lock(paths, allow_pending=True):
                rollback_locked(paths)
    except (OSError, ValueError, RuntimeError, sqlite3.Error, TypeError, KeyError) as error:
        parser.exit(1, f"Rollback refused ({type(error).__name__}); preserve recovery journal.\n")
    print("PASS: original profile restored; restart GameUnfold manually")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
