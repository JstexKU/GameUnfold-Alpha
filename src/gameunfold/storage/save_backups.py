"""Non-destructive snapshots of explicitly selected save directories (Linux)."""
import hashlib
import json
import os
import re
import shutil
import stat
import tempfile
import time
from contextlib import contextmanager, nullcontext
from dataclasses import dataclass
from pathlib import Path
from uuid import uuid4

from gameunfold.runners.prefix import sync_directory

MAX_ENTRIES = 10_000
MAX_DEPTH = 32
MAX_BYTES = 16 * 1024**3
MAX_MANIFEST = 16 * 1024**2
CHUNK = 1024**2
DIRECTORY = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
REGULAR = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK


def check_cancel(cancelled):
    if cancelled():
        raise InterruptedError("Save backup cancelled")


@contextmanager
def open_directory(path):
    """Open each component without following symbolic links, including ancestors."""
    path = Path(path)
    if not path.is_absolute() or ".." in path.parts:
        raise ValueError("Select an absolute save directory")
    fd = os.open("/", DIRECTORY)
    try:
        for name in path.parts[1:]:
            child = os.open(name, DIRECTORY, dir_fd=fd)
            os.close(fd)
            fd = child
        yield fd
    finally:
        os.close(fd)


def identity(info):
    return (info.st_dev, info.st_ino, info.st_mode, info.st_nlink,
            info.st_size, info.st_mtime_ns, info.st_ctime_ns)


def scan(fd, cancelled, *, copy_to=None, hashes=False):
    """Enumerate through directory descriptors; reject links and special/mounted files."""
    root = os.fstat(fd)
    entries = []
    total = 0

    def visit(directory, parts):
        nonlocal total
        check_cancel(cancelled)
        if len(parts) > MAX_DEPTH:
            raise ValueError("Save directory nesting limit exceeded")
        before = identity(os.fstat(directory))
        with os.scandir(directory) as listing:
            for item in listing:
                check_cancel(cancelled)
                if len(entries) >= MAX_ENTRIES:
                    raise ValueError("Save directory entry limit exceeded")
                name = item.name
                relative = parts + (name,)
                info = item.stat(follow_symlinks=False)
                if info.st_dev != root.st_dev:
                    raise ValueError("Mounted filesystem inside save directory")
                entry = {"path": "/".join(relative), "identity": identity(info)}
                entries.append(entry)
                target = copy_to.joinpath(*relative) if copy_to is not None else None
                if stat.S_ISDIR(info.st_mode):
                    entry["kind"] = "directory"
                    child = os.open(name, DIRECTORY, dir_fd=directory)
                    try:
                        if identity(os.fstat(child)) != identity(info):
                            raise ValueError("Save directory changed")
                        if target is not None:
                            target.mkdir(mode=0o700)
                        visit(child, relative)
                        if target is not None:
                            sync_directory(target)
                    finally:
                        os.close(child)
                elif stat.S_ISREG(info.st_mode) and info.st_nlink == 1:
                    entry.update(kind="file", size=info.st_size)
                    total += info.st_size
                    if total > MAX_BYTES:
                        raise ValueError("Save backup size limit exceeded")
                    if hashes or target is not None:
                        digest = hashlib.sha256()
                        file_fd = os.open(name, REGULAR, dir_fd=directory)
                        with os.fdopen(file_fd, "rb") as source:
                            if identity(os.fstat(source.fileno())) != identity(info):
                                raise ValueError("Save file changed")
                            remaining = info.st_size
                            with (os.fdopen(os.open(
                                target, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW,
                                0o600,
                            ), "wb") if target is not None else nullcontext()) as output:
                                while remaining:
                                    check_cancel(cancelled)
                                    block = source.read(min(CHUNK, remaining))
                                    if not block:
                                        raise ValueError("Save file truncated")
                                    remaining -= len(block)
                                    digest.update(block)
                                    if output is not None:
                                        output.write(block)
                                if source.read(1) or identity(os.fstat(source.fileno())) != identity(info):
                                    raise ValueError("Save file changed during copy")
                                if output is not None:
                                    output.flush()
                                    os.fsync(output.fileno())
                            entry["sha256"] = digest.hexdigest()
                else:
                    raise ValueError(f"Unsupported save entry (link or special file): {entry['path']}")
        if identity(os.fstat(directory)) != before:
            raise ValueError("Save directory changed during scan")

    visit(fd, ())
    return sorted(entries, key=lambda entry: entry["path"]), total


def inventory(entries):
    return [{key: value for key, value in entry.items() if key != "sha256"} for entry in entries]


def manifest_entries(entries):
    return [{key: value for key, value in entry.items() if key != "identity"} for entry in entries]


@dataclass(frozen=True)
class SnapshotInfo:
    name: str
    source: str = ""
    created_ns: int = 0
    size: int = 0
    files: int = 0
    error: str = ""
    kind: str = "legacy"


@dataclass(frozen=True)
class BackupHistory:
    rows: tuple[SnapshotInfo, ...]
    limited: bool


def unique_json_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate save manifest key")
        result[key] = value
    return result


def read_manifest(fd, game_key):
    file_fd = os.open("manifest.json", REGULAR, dir_fd=fd)
    with os.fdopen(file_fd, "rb") as handle:
        info = os.fstat(handle.fileno())
        if (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1
                or info.st_uid != os.geteuid() or info.st_mode & 0o022):
            raise ValueError("Invalid save manifest")
        raw = handle.read(MAX_MANIFEST + 1)
        if identity(os.fstat(handle.fileno())) != identity(info):
            raise ValueError("Save manifest changed during read")
    if len(raw) > MAX_MANIFEST:
        raise ValueError("Save manifest too large")
    try:
        manifest = json.loads(raw, object_pairs_hook=unique_json_object)
    except RecursionError as error:
        raise ValueError("Save manifest nesting too deep") from error
    if not isinstance(manifest, dict) or type(manifest.get("version")) is not int or manifest["version"] != 1:
        raise ValueError("Invalid save manifest")
    if manifest.get("game_key") != game_key:
        raise ValueError("Snapshot belongs to a different game")
    if manifest.get("kind", "legacy") not in ("legacy", "manual", "automatic", "safety"):
        raise ValueError("Invalid snapshot kind")
    source = manifest.get("source")
    created = manifest.get("created_ns")
    size = manifest.get("bytes")
    entries = manifest.get("entries")
    if (not isinstance(source, str) or not source or len(source) > 4096
            or not Path(source).is_absolute() or ".." in Path(source).parts
            or any(ord(char) < 32 or ord(char) == 127 for char in source)
            or type(created) is not int or not 0 <= created <= 253402214399 * 10**9
            or type(size) is not int or not 0 <= size <= MAX_BYTES
            or not isinstance(entries, list) or len(entries) > MAX_ENTRIES):
        raise ValueError("Invalid save manifest summary")
    if any(not isinstance(entry, dict) or entry.get("kind") not in ("file", "directory")
           for entry in entries):
        raise ValueError("Invalid save manifest entries")
    return manifest


class SaveBackups:
    def __init__(self, root):
        self.root = Path(root).absolute()

    def directory(self, game_key):
        if not isinstance(game_key, str) or not re.fullmatch(r"[a-f0-9]{32}", game_key):
            raise ValueError("Invalid game identity")
        return self.root / game_key

    def create(self, game_key, source, cancelled=lambda: False, *, kind="manual"):
        """Copy only the selected directory; publish only a fully verified snapshot."""
        if kind not in ("manual", "automatic", "safety"):
            raise ValueError("Invalid snapshot kind")
        folder = self.directory(game_key)
        source = Path(source)
        if not source.is_absolute() or ".." in source.parts:
            raise ValueError("Select an absolute save directory")
        resolved = source.resolve(strict=True)
        root = self.root.resolve()
        if resolved == Path("/") or resolved.is_relative_to(root) or root.is_relative_to(resolved):
            raise ValueError("Save source and backup storage must not overlap")
        check_cancel(cancelled)
        with open_directory(source) as fd:
            initial_root = identity(os.fstat(fd))
            before, total = scan(fd, cancelled)
            folder.mkdir(mode=0o700, parents=True, exist_ok=True)
            with open_directory(folder):
                pass
            if total + 1024**2 > shutil.disk_usage(folder).free:
                raise OSError("Insufficient free disk space for save backup")
            name = f"{time.time_ns()}-{uuid4().hex}"
            with tempfile.TemporaryDirectory(prefix=".pending-", dir=folder) as temporary:
                staged = Path(temporary) / "snapshot"
                staged.mkdir(mode=0o700)
                payload = staged / "files"
                payload.mkdir(mode=0o700)
                copied, copied_total = scan(fd, cancelled, copy_to=payload)
                after, _ = scan(fd, cancelled)
                with open_directory(source) as current:
                    if identity(os.fstat(current)) != initial_root:
                        raise ValueError("Save source changed")
                if before != inventory(copied) or before != after or copied_total != total:
                    raise ValueError("Save files changed during backup")
                manifest = {
                    "version": 1, "game_key": game_key, "source": str(source), "kind": kind,
                    "created_ns": time.time_ns(), "bytes": total, "entries": manifest_entries(copied),
                }
                raw = json.dumps(manifest, ensure_ascii=True, separators=(",", ":")).encode()
                if len(raw) > MAX_MANIFEST:
                    raise ValueError("Save manifest too large")
                manifest_fd = os.open(staged / "manifest.json",
                                      os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
                with os.fdopen(manifest_fd, "wb") as handle:
                    handle.write(raw)
                    handle.flush()
                    os.fsync(handle.fileno())
                self._verify(staged, game_key, cancelled)
                check_cancel(cancelled)
                sync_directory(payload)
                sync_directory(staged)
                destination = folder / name
                staged.rename(destination)
                sync_directory(folder)
            return destination

    def snapshots(self, game_key, cancelled=lambda: False):
        folder = self.directory(game_key)
        if not folder.exists():
            return ()
        with open_directory(folder) as fd, os.scandir(fd) as listing:
            paths = []
            for item in listing:
                check_cancel(cancelled)
                if (re.fullmatch(r"(?:archived-)?[0-9]{1,20}-[a-f0-9]{32}", item.name)
                        and item.is_dir(follow_symlinks=False)):
                    paths.append(folder / item.name)
            return tuple(sorted(
                paths, key=lambda path: int(path.name.removeprefix("archived-").split("-")[0]),
                reverse=True,
            ))

    def history(self, game_key, cancelled=lambda: False):
        """Inspect recent manifest summaries, not payload integrity."""
        rows = []
        snapshots = self.snapshots(game_key, cancelled)
        for snapshot in snapshots[:100]:
            check_cancel(cancelled)
            try:
                with open_directory(snapshot) as fd:
                    data = read_manifest(fd, game_key)
                rows.append(SnapshotInfo(
                    snapshot.name, data["source"], data["created_ns"], data["bytes"],
                    sum(entry["kind"] == "file" for entry in data["entries"]),
                    kind=data.get("kind", "legacy"),
                ))
            except (OSError, ValueError, RecursionError):
                rows.append(SnapshotInfo(snapshot.name, error="Manifest unavailable or invalid"))
        return BackupHistory(tuple(rows), len(snapshots) > 100)

    def verify(self, game_key, name, cancelled=lambda: False):
        if not isinstance(name, str) or not re.fullmatch(r"(?:archived-)?[0-9]{1,20}-[a-f0-9]{32}", name):
            raise ValueError("Invalid snapshot identity")
        return self._verify(self.directory(game_key) / name, game_key, cancelled)

    @staticmethod
    def _verify(snapshot, game_key, cancelled):
        with open_directory(snapshot) as fd:
            manifest = read_manifest(fd, game_key)
            payload = os.open("files", DIRECTORY, dir_fd=fd)
            try:
                actual, total = scan(payload, cancelled, hashes=True)
            finally:
                os.close(payload)
            if manifest.get("entries") != manifest_entries(actual) or manifest.get("bytes") != total:
                raise ValueError("Save backup integrity check failed")
            return manifest
