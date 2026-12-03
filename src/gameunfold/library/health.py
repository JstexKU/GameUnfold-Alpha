"""Review and explicitly repair local executable paths without moving game files."""
import sqlite3
from contextlib import closing
from dataclasses import dataclass, replace
from pathlib import Path

from gameunfold.library.local import validate_exe
from gameunfold.runners.prefix import Prefix
from gameunfold.runners.proton import valid_proton
from gameunfold.storage.profile_relocation import path_value

MAX_GAMES = 2000


@dataclass(frozen=True)
class HealthRow:
    key: str
    title: str
    previous: str | None
    target: str | None
    status: str
    identity: tuple[int, ...] | None = None


def file_identity(path):
    info = path.stat()
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns


def review(library, old=None, new=None, *, individual=None):
    if individual is not None and (old is not None or new is not None):
        raise ValueError("Choose one repair mode")
    if (old is None) != (new is None):
        raise ValueError("Both roots are required")
    if old is not None:
        old = path_value(str(old))
        new = path_value(str(new))
        if old is None or new is None or old == Path("/") or new == Path("/"):
            raise ValueError("Choose absolute non-root directories")
        new = new.resolve(strict=True)
        if not new.is_dir() or old == new or new == Path("/"):
            raise ValueError("Choose a different existing directory")
    games = library.list()
    if len(games) > MAX_GAMES:
        raise ValueError("Library exceeds review limit")
    rows = []
    destinations = {}
    for game in games:
        path = path_value(game.executable)
        target = None
        identity = None
        status = "INVALID"
        if path is not None:
            try:
                target = str(validate_exe(path))
                identity = file_identity(Path(target))
                status = "READY"
            except FileNotFoundError:
                status = "MISSING"
            except (OSError, ValueError, RuntimeError):
                status = "INVALID"
            if status == "MISSING" and old is not None and path.is_relative_to(old):
                candidate = new / path.relative_to(old)
                try:
                    resolved = candidate.resolve(strict=True)
                    if not resolved.is_relative_to(new):
                        status = "OUTSIDE_ROOT"
                    else:
                        resolved = validate_exe(resolved)
                        if not resolved.is_relative_to(new):
                            status = "OUTSIDE_ROOT"
                        else:
                            target = str(resolved)
                            identity = file_identity(resolved)
                            status = "REPAIR"
                except FileNotFoundError:
                    pass
                except (OSError, ValueError, RuntimeError):
                    status = "INVALID_TARGET"
        if individual is not None and game.prefix_key == individual[0]:
            if status not in {"MISSING", "INVALID"}:
                raise ValueError("Only unavailable executable paths can be repaired")
            candidate = path_value(str(individual[1]))
            if candidate is None:
                raise ValueError("Choose an absolute executable path")
            resolved = validate_exe(candidate)
            target = str(resolved)
            identity = file_identity(resolved)
            status = "REPAIR"
        effective = target if status in {"READY", "REPAIR"} else None
        if effective:
            destinations.setdefault(("path", effective), []).append(game.prefix_key)
            if identity is not None:
                destinations.setdefault(("inode", *identity[:2]), []).append(game.prefix_key)
        rows.append(HealthRow(game.prefix_key, game.title, game.executable, target, status, identity))
    if individual is not None and not any(row.key == individual[0] for row in rows):
        raise ValueError("Game record no longer exists")
    conflicts = {key for keys in destinations.values() if len(keys) > 1 for key in keys}
    return tuple(
        replace(row, status="CONFLICT")
        if row.key in conflicts else row for row in rows
    )


def apply(library, old, new, reviewed, *, individual=None):
    """Update only executable fields, atomically, after checking the reviewed snapshot."""
    if any(row.status == "CONFLICT" for row in reviewed):
        raise ValueError("Conflicting executable paths")
    changes = [row for row in reviewed if row.status == "REPAIR"]
    if not changes:
        raise ValueError("No paths to repair")
    if review(library, old, new, individual=individual) != reviewed:
        raise ValueError("Library or target changed; review again")
    with closing(sqlite3.connect(library.path)) as conn, conn:
        conn.execute("BEGIN IMMEDIATE")
        records = conn.execute("SELECT prefix_key,title,executable FROM games").fetchall()
        if set(records) != {(row.key, row.title, row.previous) for row in reviewed}:
            raise ValueError("Library changed; review again")
        # Recheck all reviewed available paths while holding the database write lock.
        for row in reviewed:
            if row.status not in {"READY", "REPAIR"}:
                continue
            path = validate_exe(Path(row.previous if row.status == "READY" else row.target))
            if str(path) != row.target or file_identity(path) != row.identity:
                raise ValueError("Target changed; review again")
        for row in changes:
            cursor = conn.execute(
                "UPDATE games SET executable=? WHERE prefix_key=? AND executable IS ?",
                (row.target, row.key, row.previous),
            )
            if cursor.rowcount != 1:
                raise ValueError("Game changed; review again")
    return tuple(row.key for row in changes)


@dataclass(frozen=True)
class Resources:
    key: str
    runner: str
    prefix: str
    cover: str

    @property
    def problematic(self):
        return (self.runner in {"UNSELECTED", "UNAVAILABLE"}
                or self.prefix in {"UNAVAILABLE", "INCOMPLETE", "PENDING"}
                or self.cover == "UNAVAILABLE")


def resources(library, default_runner, prefix_root):
    games = library.list()
    if len(games) > MAX_GAMES:
        raise ValueError("Library exceeds review limit")
    result = {}
    runner_cache = {}
    for game in games:
        runner = game.runner or default_runner
        if not runner:
            runner_state = "UNSELECTED"
        else:
            if runner not in runner_cache:
                try:
                    path = path_value(runner)
                    runner_cache[runner] = path is not None and valid_proton(path)
                except (OSError, ValueError, RuntimeError):
                    runner_cache[runner] = False
            runner_state = "READY" if runner_cache[runner] else "UNAVAILABLE"
        try:
            root = path_value(game.prefix_root) if game.prefix_root else Path(prefix_root)
            if root is None or (game.prefix_root and not root.is_dir()):
                prefix_state = "UNAVAILABLE"
            else:
                manager = Prefix(root, game.prefix_key)
                manager.check()
                if manager.restore_journal.exists() or manager.restore_journal.is_symlink():
                    prefix_state = "PENDING"
                elif manager.path.is_dir():
                    prefix_state = "READY"
                else:
                    prefix_state = "NEW"
        except (OSError, ValueError, RuntimeError):
            prefix_state = "INCOMPLETE"
        cover_state = "NONE"
        if game.cover:
            try:
                cover = path_value(game.cover)
                cover_state = "READY" if cover is not None and cover.is_file() else "UNAVAILABLE"
            except (OSError, ValueError, RuntimeError):
                cover_state = "UNAVAILABLE"
        result[game.prefix_key] = Resources(game.prefix_key, runner_state, prefix_state, cover_state)
    return result
