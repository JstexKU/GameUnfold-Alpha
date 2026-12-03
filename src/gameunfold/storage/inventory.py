"""Bounded, read-only Linux storage inventory. No deletion or content reads."""
import os
import stat
from dataclasses import dataclass
from pathlib import Path

from gameunfold.downloads.store import validate_folder
from gameunfold.runners.prefix import game_directory
from gameunfold.storage.save_backups import DIRECTORY, check_cancel, open_directory

MAX_ENTRIES = 200_000
MAX_DEPTH = 64
MAX_TARGETS = 512


@dataclass(frozen=True)
class Target:
    category: str
    label: str
    path: Path
    estimated: bool = False


@dataclass(frozen=True)
class Usage:
    target: Target
    files: int = 0
    logical: int = 0
    allocated: int = 0
    shared: int = 0
    skipped: int = 0
    status: str = "ok"


@dataclass(frozen=True)
class Filesystem:
    device: int
    path: Path
    total: int
    free: int
    available: int


@dataclass(frozen=True)
class Inventory:
    rows: tuple[Usage, ...]
    filesystems: tuple[Filesystem, ...]
    limited: bool

    @property
    def logical(self):
        return sum(row.logical for row in self.rows)

    @property
    def allocated(self):
        return sum(row.allocated for row in self.rows)


def inventory(targets, cancelled=lambda: False, *, limit=MAX_ENTRIES, depth=MAX_DEPTH):
    """Attribute regular-file bytes once, in target order, by device and inode.

    Counts are estimates of observed files, not reclaimable bytes or exclusive
    physical disk use. Shared directory subtrees and hard links are counted once.
    """
    if not 1 <= limit <= MAX_ENTRIES or not 0 <= depth <= MAX_DEPTH:
        raise ValueError("Invalid storage scan limits")
    rows = []
    filesystems = {}
    seen_files = set()
    seen_dirs = set()
    entries = 0
    limited = False

    for index, target in enumerate(targets):
        check_cancel(cancelled)
        if index >= MAX_TARGETS:
            limited = True
            break
        files = logical = allocated = shared = skipped = 0
        partial = False
        path = Path(target.path)

        def visit(fd, level, device):
            nonlocal entries, files, logical, allocated, shared, skipped, partial, limited
            check_cancel(cancelled)
            info = os.fstat(fd)
            key = info.st_dev, info.st_ino
            if key in seen_dirs:
                shared += 1
                return
            if level > depth:
                partial = limited = True
                skipped += 1
                return
            seen_dirs.add(key)
            with os.scandir(fd) as listing:
                for entry in listing:
                    check_cancel(cancelled)
                    if entries >= limit:
                        partial = limited = True
                        return
                    entries += 1
                    try:
                        child_info = entry.stat(follow_symlinks=False)
                        if child_info.st_dev != device:
                            skipped += 1
                            partial = True
                            continue
                        identity = child_info.st_dev, child_info.st_ino
                        if stat.S_ISREG(child_info.st_mode):
                            if identity in seen_files:
                                shared += 1
                                continue
                            seen_files.add(identity)
                            files += 1
                            logical += child_info.st_size
                            allocated += child_info.st_blocks * 512
                        elif stat.S_ISDIR(child_info.st_mode):
                            child = os.open(entry.name, DIRECTORY, dir_fd=fd)
                            try:
                                actual = os.fstat(child)
                                if (actual.st_dev, actual.st_ino) != identity:
                                    skipped += 1
                                    partial = True
                                    continue
                                visit(child, level + 1, device)
                            finally:
                                os.close(child)
                        else:
                            # Symlinks and special files are never followed or opened.
                            skipped += 1
                    except InterruptedError:
                        raise
                    except OSError:
                        skipped += 1
                        partial = True
                    if entries >= limit:
                        partial = limited = True
                        return

        status = "ok"
        try:
            if not path.is_absolute() or ".." in path.parts or path == Path("/"):
                raise ValueError("Unsafe inventory target")
            with open_directory(path) as fd:
                device = os.fstat(fd).st_dev
                if device not in filesystems:
                    fs = os.fstatvfs(fd)
                    block = fs.f_frsize or fs.f_bsize
                    filesystems[device] = Filesystem(
                        device, path, fs.f_blocks * block, fs.f_bfree * block,
                        fs.f_bavail * block,
                    )
                visit(fd, 0, device)
        except InterruptedError:
            raise
        except FileNotFoundError:
            status = "missing"
        except (OSError, ValueError):
            status = "unavailable"
        if status == "ok" and partial:
            status = "partial"
        rows.append(Usage(target, files, logical, allocated, shared, skipped, status))
        if entries >= limit:
            limited = True
            break
    return Inventory(tuple(rows), tuple(filesystems.values()), limited)


def library_targets(paths, games):
    """Known prefix directories first; EXE parents are only approximate game roots."""
    games = tuple(games)
    targets = []
    for game in games:
        root = Path(game.prefix_root) if game.prefix_root else paths.data / "prefixes/games"
        try:
            folder = game_directory(root, game.prefix_key)
        except (OSError, ValueError, RuntimeError):
            continue
        targets.extend((
            Target("prefix", game.title, folder / "live"),
            Target("prefix_backups", game.title, folder / "backups"),
        ))
    targets.append(Target("save_backups", "Save backups", paths.data / "save-backups"))
    for game in games:
        if game.executable:
            exe = Path(game.executable)
            if exe.is_absolute() and exe.parent != Path("/") and exe.parent != Path.home():
                targets.append(Target("game_estimate", game.title, exe.parent, estimated=True))
    return tuple(targets)



def application_targets(paths, games, runners, downloads):
    """Known locations before EXE parent estimates; never infer payload ownership."""
    library = library_targets(paths, games)
    targets = [target for target in library if not target.estimated]
    for runner in runners:
        targets.append(Target("proton", f"{runner.name} [{runner.source}]", runner.path))
    for record in downloads:
        try:
            folder = validate_folder(record)
        except (OSError, ValueError, RuntimeError):
            continue
        targets.append(Target("download", record.name, folder))
    targets.extend((
        Target("runner_storage", "Managed runner storage (remaining)", paths.data / "runners/proton"),
        Target("download_cache", "Download cache", paths.state / "downloads/cache"),
        Target("logs", "Logs and telemetry", paths.state / "logs"),
        Target("cache", "Application cache", paths.cache),
        Target("download_state", "Download records (remaining)", paths.state / "downloads"),
        Target("prefix_storage", "Managed prefixes (remaining)", paths.data / "prefixes"),
    ))
    targets.extend(target for target in library if target.estimated)
    return tuple(targets)
