"""Non-destructive persistent prefix migration, snapshots and rollback."""
import hashlib
import os
import re
import shutil
import stat
import tempfile
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from uuid import uuid4


def legacy_path(root: Path, executable: Path, runner: Path) -> Path:
    key = hashlib.sha256(
        os.fsencode(executable.resolve()) + b"\0" + os.fsencode(runner.resolve())
    ).hexdigest()
    return root / key


def game_directory(root: Path, key: str) -> Path:
    if not re.fullmatch(r"[a-f0-9]{32}", key or ""):
        raise ValueError("Invalid game prefix identity")
    return root.resolve() / key


def safe_directory(path: Path):
    try:
        info = path.lstat()
    except FileNotFoundError:
        return
    if (not stat.S_ISDIR(info.st_mode) or info.st_uid != os.geteuid()
            or info.st_mode & 0o022):
        raise ValueError(f"Invalid managed directory: {path}")


def safe_marker(fd, label):
    info = os.fstat(fd)
    if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.geteuid()
            or info.st_nlink != 1 or info.st_mode & 0o022):
        raise ValueError(f"Invalid {label}")


def write_private_marker(path, value, encoding):
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, "w", encoding=encoding) as handle:
        handle.write(value)
        handle.flush()
        os.fsync(handle.fileno())


def read_runner_marker(marker):
    """Read a bounded regular marker without following its final symlink."""
    try:
        fd = os.open(marker, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except FileNotFoundError:
        return None
    with os.fdopen(fd, "rb") as handle:
        safe_marker(handle.fileno(), "runner marker")
        raw = handle.read(16385)
    if len(raw) > 16384:
        raise ValueError("Oversized runner marker")
    value = raw.decode("utf-8").strip()
    if not value or not Path(value).is_absolute() or "\x00" in value:
        raise ValueError("Invalid runner marker")
    return value


def sync_directory(path):
    fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def copy_tree(source: Path, target: Path):
    """Copy files without following links; rebase absolute internal Wine links."""
    safe_directory(source)
    if not source.is_dir():
        raise ValueError("Source prefix missing")
    source = source.absolute()
    # copytree may expand sparse files and duplicate hardlinks. Count each regular path.
    required = 0

    def fail(error):
        raise error

    for folder, _dirs, files in os.walk(source, followlinks=False, onerror=fail):
        for name in files:
            info = (Path(folder) / name).lstat()
            if stat.S_ISREG(info.st_mode):
                required += info.st_size
    if required > shutil.disk_usage(target.parent).free:
        raise OSError("Insufficient free disk space for prefix copy")
    shutil.copytree(source, target, symlinks=True)
    for folder, dirs, files in os.walk(target, followlinks=False):
        for name in (*dirs, *files):
            link = Path(folder) / name
            if not link.is_symlink():
                continue
            raw = os.readlink(link)
            old_parent = source / link.parent.relative_to(target)
            old_target = Path(os.path.normpath(os.path.join(old_parent, raw)))
            if old_target.is_relative_to(source):
                new_target = target / old_target.relative_to(source)
                replacement = os.path.relpath(new_target, link.parent)
            elif not os.path.isabs(raw):
                replacement = str(old_target)
            else:
                continue
            if replacement != raw:
                link.unlink()
                link.symlink_to(replacement)


@dataclass(frozen=True)
class Usage:
    logical: int
    allocated: int


@dataclass(frozen=True)
class PrefixUsage:
    active: Usage
    backups: Usage
    backup_count: int


def directory_usage(root: Path, seen=None) -> Usage:
    """Count unique regular files and allocated inode blocks without following links."""
    safe_directory(root)
    if not root.is_dir():
        raise ValueError("Directory unavailable")
    seen = set() if seen is None else seen
    logical = allocated = 0

    def count(path):
        nonlocal logical, allocated
        info = path.lstat()
        if stat.S_ISLNK(info.st_mode):
            return
        identity = (info.st_dev, info.st_ino)
        if identity in seen:
            return
        seen.add(identity)
        allocated += info.st_blocks * 512
        if stat.S_ISREG(info.st_mode):
            logical += info.st_size

    def fail(error):
        raise error

    count(root)
    for folder, dirs, files in os.walk(root, followlinks=False, onerror=fail):
        for name in (*dirs, *files):
            count(Path(folder) / name)
    return Usage(logical, allocated)


class Prefix:
    def __init__(self, root: Path, key: str):
        self.root = Path(root).absolute()
        self.directory = game_directory(root, key)
        self.live = self.directory / "live"
        self.path = self.live / "prefix"
        self.backups = self.directory / "backups"
        self.restore_journal = self.directory / ".restore-pending"

    def check(self):
        for path in (self.root, self.directory, self.live, self.path, self.backups):
            safe_directory(path)
        if self.live.exists() and not self.path.is_dir():
            raise ValueError("Incomplete live prefix; restore a backup before launch")

    def last_runner(self) -> str | None:
        self.check()
        return read_runner_marker(self.live / "runner.txt")

    def mark(self, runner: str):
        temporary = self.live / f".runner-{uuid4().hex}"
        try:
            write_private_marker(temporary, runner, "utf-8")
            temporary.replace(self.live / "runner.txt")
            sync_directory(self.live)
        finally:
            temporary.unlink(missing_ok=True)

    def snapshots(self):
        self.check()
        if not self.backups.is_dir():
            return []
        return sorted(
            (p for p in self.backups.iterdir()
             if not p.is_symlink() and p.is_dir() and (p / "prefix").is_dir()
             and not (p / "prefix").is_symlink()),
            reverse=True,
        )

    def backup(self):
        self.check()
        if not self.path.is_dir():
            raise ValueError("No initialized prefix")
        self.backups.mkdir(parents=True, exist_ok=True, mode=0o700)
        name = f"{datetime.now():%Y%m%d-%H%M%S}-{uuid4().hex}"
        with tempfile.TemporaryDirectory(prefix=".snapshot-", dir=self.directory) as temp:
            target = Path(temp) / "snapshot"
            copy_tree(self.live, target)
            destination = self.backups / name
            target.rename(destination)
        return destination

    def pending_restore(self):
        """Return the original backup location for a locally interrupted restore."""
        self.check()
        try:
            fd = os.open(self.restore_journal, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        except FileNotFoundError:
            return None
        with os.fdopen(fd, "rb") as handle:
            safe_marker(handle.fileno(), "restore journal")
            raw = handle.read(128)
        name = raw.decode("ascii")
        if not re.fullmatch(r"before-restore-[a-f0-9]{32}", name):
            raise ValueError("Invalid restore journal")
        return self.backups / name

    def begin_restore(self, previous):
        temporary = self.directory / f".restore-journal-{uuid4().hex}"
        try:
            write_private_marker(temporary, previous.name, "ascii")
            temporary.replace(self.restore_journal)
            sync_directory(self.directory)
        finally:
            temporary.unlink(missing_ok=True)

    def finish_restore(self):
        self.restore_journal.unlink(missing_ok=True)
        sync_directory(self.directory)

    def recover_restore(self):
        """Under the manager lock, roll back a missing live tree without guessing."""
        self.check()
        previous = self.pending_restore()
        if previous is None:
            return None
        safe_directory(previous)
        safe_directory(previous / "prefix")
        if not self.live.exists():
            if not (previous / "prefix").is_dir():
                raise ValueError("Interrupted restore: original prefix is unavailable")
            previous.rename(self.live)
            sync_directory(self.backups)
            sync_directory(self.directory)
            self.finish_restore()
            return previous
        # Original or replacement is present; preserve every existing backup.
        self.finish_restore()
        return None

    def restore(self, snapshot: Path):
        self.check()
        if snapshot not in self.snapshots():
            raise ValueError("Invalid backup selection")
        recovered = self.recover_restore()
        if snapshot == recovered:
            return
        self.check()
        if snapshot not in self.snapshots():
            raise ValueError("Invalid backup selection")
        safe_directory(snapshot)
        safe_directory(snapshot / "prefix")
        # Stage a complete copy first. Keep the current live state as another backup.
        with tempfile.TemporaryDirectory(prefix=".restore-", dir=self.directory) as temp:
            staged = Path(temp) / "live"
            copy_tree(snapshot, staged)
            previous = None
            if self.live.exists():
                previous = self.backups / f"before-restore-{uuid4().hex}"
                self.begin_restore(previous)
                self.live.rename(previous)
                sync_directory(self.backups)
                sync_directory(self.directory)
            try:
                staged.rename(self.live)
                sync_directory(self.directory)
            except OSError:
                if previous is not None and not self.live.exists():
                    self.recover_restore()
                raise
            if previous is not None:
                self.finish_restore()

    def prepare(self, executable: Path, runner: Path, legacy: Path, known_runners=()):
        self.recover_restore()
        self.check()
        selected = str(runner.resolve())
        if not self.live.exists():
            if self.snapshots():
                raise ValueError("Live prefix missing; restore an existing backup first")
            candidates = {}
            for item in (runner, *known_runners):
                old = legacy_path(legacy, executable, item)
                if old.exists() or old.is_symlink():
                    safe_directory(old)
                    candidates[old] = str(item.resolve())
            preferred = legacy_path(legacy, executable, runner)
            if preferred in candidates:
                source = preferred
            elif len(candidates) == 1:
                source = next(iter(candidates))
            elif candidates:
                raise ValueError("Multiple old prefixes: select the original Proton first")
            else:
                source = None
            self.directory.mkdir(parents=True, exist_ok=True, mode=0o700)
            with tempfile.TemporaryDirectory(prefix=".migrate-", dir=self.directory) as temp:
                stage = Path(temp) / "live"
                stage.mkdir(mode=0o700)
                if source:
                    copy_tree(source, stage / "prefix")
                    write_private_marker(stage / "runner.txt", candidates[source], "utf-8")
                else:
                    (stage / "prefix").mkdir(mode=0o700)
                stage.rename(self.live)
        prior = self.last_runner()
        if prior != selected:
            if prior is not None or any(self.path.iterdir()):
                self.backup()
            self.mark(selected)
        return self.path

    def size(self):
        self.check()
        return directory_usage(self.path).logical

    def usage(self) -> PrefixUsage:
        self.check()
        seen = set()
        active = directory_usage(self.path, seen)
        backups = directory_usage(self.backups, seen) if self.backups.is_dir() else Usage(0, 0)
        return PrefixUsage(active, backups, len(self.snapshots()))
