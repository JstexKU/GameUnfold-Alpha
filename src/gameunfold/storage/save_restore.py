"""Explicit single-directory restore using Linux atomic directory exchange."""
import ctypes
import hashlib
import json
import os
import shutil
import stat
import tempfile
from dataclasses import dataclass
from pathlib import Path

from gameunfold.runners.prefix import sync_directory
from gameunfold.storage.save_backups import (
    DIRECTORY,
    check_cancel,
    identity,
    manifest_entries,
    open_directory,
    read_manifest,
    scan,
)
from gameunfold.storage.save_locations import validate_location


@dataclass(frozen=True)
class RestorePlan:
    game_key: str
    name: str
    source: Path
    snapshot_digest: str
    current_digest: str
    current_identity: tuple
    size: int
    files: int


@dataclass(frozen=True)
class Restored:
    source: Path
    previous: Path
    safety_backup: Path


def digest(value):
    raw = json.dumps(value, sort_keys=True, ensure_ascii=True, separators=(",", ":")).encode()
    return hashlib.sha256(raw).hexdigest()


def current_state(source, cancelled):
    with open_directory(source) as fd:
        root = identity(os.fstat(fd))
        entries, _ = scan(fd, cancelled, hashes=True)
        if identity(os.fstat(fd)) != root:
            raise ValueError("Current save directory changed")
    return root, digest(entries), manifest_entries(entries)


def preview(backups, key, name, locations, cancelled=lambda: False):
    manifest = backups.verify(key, name, cancelled)
    source = Path(manifest["source"])
    if source not in locations:
        raise ValueError("Snapshot source is not a configured save directory")
    source = validate_location(source, backups.root)
    root, state, _ = current_state(source, cancelled)
    return RestorePlan(key, name, source, digest(manifest), state, root,
                       manifest["bytes"], sum(e["kind"] == "file" for e in manifest["entries"]))


def exchange(parent_fd, first, second):
    """Never fall back to a multi-step destructive rename."""
    libc = ctypes.CDLL(None, use_errno=True)
    try:
        rename = libc.renameat2
    except AttributeError as error:
        raise OSError("Atomic directory exchange is unavailable") from error
    rename.argtypes = [ctypes.c_int, ctypes.c_char_p, ctypes.c_int, ctypes.c_char_p, ctypes.c_uint]
    rename.restype = ctypes.c_int
    if rename(parent_fd, os.fsencode(first), parent_fd, os.fsencode(second), 2) != 0:
        code = ctypes.get_errno()
        raise OSError(code, os.strerror(code))


def restore(backups, confirmed, locations, cancelled=lambda: False):
    if not isinstance(confirmed, RestorePlan):
        raise TypeError("Confirmed restore plan required")
    plan = preview(backups, confirmed.game_key, confirmed.name, locations, cancelled)
    if plan != confirmed:
        raise ValueError("Restore preview changed; review again")
    source = plan.source
    if source.parent == source:
        raise ValueError("Invalid restore destination")
    safety = backups.create(plan.game_key, source, cancelled, kind="safety")
    safety_manifest = backups.verify(plan.game_key, safety.name, cancelled)
    root, state, content = current_state(source, cancelled)
    if (root, state) != (plan.current_identity, plan.current_digest):
        raise ValueError("Current saves changed; review again")
    if safety_manifest["entries"] != content:
        raise ValueError("Safety backup does not match current saves")
    if plan.size + 1024**2 > shutil.disk_usage(source.parent).free:
        raise OSError("Insufficient free space for restore staging")
    # Stage on the same filesystem, with a recognizable name. Once exchanged,
    # this path holds the original directory and MUST NEVER be auto-cleaned.
    with open_directory(source.parent) as parent_fd:
        parent_identity = identity(os.fstat(parent_fd))[:2]
        stage = Path(tempfile.mkdtemp(prefix=".gameunfold-before-restore-", dir=source.parent))
        swapped = False
        stage_id = None
        try:
            with open_directory(stage) as fd:
                stage_id = identity(os.fstat(fd))[:2]
            snapshot = backups.directory(plan.game_key) / plan.name
            with open_directory(snapshot) as fd:
                manifest = read_manifest(fd, plan.game_key)
                if digest(manifest) != plan.snapshot_digest:
                    raise ValueError("Snapshot changed; review again")
                payload = os.open("files", DIRECTORY, dir_fd=fd)
                try:
                    entries, total = scan(payload, cancelled, copy_to=stage)
                finally:
                    os.close(payload)
            if manifest_entries(entries) != manifest["entries"] or total != plan.size:
                raise ValueError("Snapshot content changed")
            with open_directory(stage) as fd:
                checked, total = scan(fd, cancelled, hashes=True)
                if manifest_entries(checked) != manifest["entries"] or total != plan.size:
                    raise ValueError("Staged restore verification failed")
                os.fchmod(fd, stat.S_IMODE(plan.current_identity[2]) & 0o777)
                os.fsync(fd)
            sync_directory(stage)
            root, state, _ = current_state(source, cancelled)
            if (root, state) != (plan.current_identity, plan.current_digest):
                raise ValueError("Current saves changed; review again")
            with open_directory(source.parent) as current_parent:
                if identity(os.fstat(current_parent))[:2] != parent_identity:
                    raise ValueError("Restore parent changed")
            if identity(os.stat(source.name, dir_fd=parent_fd, follow_symlinks=False)) != root:
                raise ValueError("Restore destination changed")
            if identity(os.stat(stage.name, dir_fd=parent_fd, follow_symlinks=False))[:2] != stage_id:
                raise ValueError("Restore staging changed")
            check_cancel(cancelled)
            os.fsync(parent_fd)
            # Atomic commit point. No cancellation/cleanup of original after this call.
            exchange(parent_fd, source.name, stage.name)
            swapped = True
            os.fsync(parent_fd)
            return Restored(source, stage, safety)
        finally:
            if not swapped and stage_id is not None:
                try:
                    # On interruption after the syscall, original inode is NOT stage_id.
                    info = os.stat(stage.name, dir_fd=parent_fd, follow_symlinks=False)
                    if identity(info)[:2] == stage_id:
                        shutil.rmtree(stage.name, dir_fd=parent_fd)
                except FileNotFoundError:
                    pass
