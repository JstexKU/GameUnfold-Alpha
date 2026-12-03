"""Read-only save directory discovery and explicitly approved per-game locations."""
import os
import sqlite3
import stat
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path

from gameunfold.storage.save_backups import DIRECTORY, check_cancel, open_directory

MAX_SCAN = 5000
MAX_DEPTH = 6
MAX_CANDIDATES = 100
MAX_LOCATIONS = 8
NAMES = {"save", "saves", "savegame", "savegames", "savedgames", "savedata", "savefiles"}
AREAS = ("Documents", "My Documents", "Saved Games", "AppData/Local",
         "AppData/LocalLow", "AppData/Roaming")


@dataclass(frozen=True)
class Discovery:
    paths: tuple[Path, ...]
    limited: bool


def discover(prefix, cancelled=lambda: False):
    prefix = Path(prefix)
    candidates = set()
    count = 0
    limited = False

    def visit(fd, path, depth, device):
        nonlocal count, limited
        check_cancel(cancelled)
        if depth > MAX_DEPTH or count >= MAX_SCAN or len(candidates) >= MAX_CANDIDATES:
            limited = True
            return
        with os.scandir(fd) as listing:
            for item in listing:
                check_cancel(cancelled)
                if count >= MAX_SCAN or len(candidates) >= MAX_CANDIDATES:
                    limited = True
                    break
                count += 1
                try:
                    info = item.stat(follow_symlinks=False)
                    if not stat.S_ISDIR(info.st_mode) or info.st_dev != device:
                        continue
                    child = os.open(item.name, DIRECTORY, dir_fd=fd)
                    try:
                        current = path / item.name
                        if os.fstat(child).st_dev != device:
                            continue
                        if "".join(c for c in item.name.casefold() if c.isalnum()) in NAMES:
                            candidates.add(current)
                        else:
                            visit(child, current, depth + 1, device)
                    finally:
                        os.close(child)
                except OSError:
                    limited = True

    users = prefix / "drive_c/users"
    try:
        with open_directory(users) as fd, os.scandir(fd) as listing:
            device = os.fstat(fd).st_dev
            for user in listing:
                check_cancel(cancelled)
                count += 1
                if count >= MAX_SCAN:
                    limited = True
                    break
                if not user.is_dir(follow_symlinks=False):
                    continue
                for area in AREAS:
                    path = users / user.name / area
                    try:
                        with open_directory(path) as child:
                            if os.fstat(child).st_dev != device:
                                continue
                            # "Saved Games" may contain several games; show only subdirectories.
                            visit(child, path, 0, device)
                    except (FileNotFoundError, NotADirectoryError):
                        continue
                    except OSError:
                        limited = True
    except (FileNotFoundError, NotADirectoryError):
        return Discovery((), False)
    return Discovery(tuple(sorted(candidates)), limited)


def validate_location(path, backup_root):
    path = Path(path)
    if not path.is_absolute() or ".." in path.parts or path == Path("/"):
        raise ValueError("Select an absolute, specific save directory")
    with open_directory(path):
        pass
    root = Path(backup_root).resolve()
    if path.is_relative_to(root) or root.is_relative_to(path):
        raise ValueError("Save source overlaps backup storage")
    if path == Path.home() or path in (Path("/home"), Path("/var"), Path("/usr"), Path("/etc")):
        raise ValueError("Select a specific save directory, not a system or home root")
    return path


@dataclass(frozen=True)
class AutoPolicy:
    before: bool = False
    after: bool = False


class SaveLocations:
    def __init__(self, path, backup_root):
        self.path = Path(path)
        self.backup_root = Path(backup_root)

    def get(self, key):
        if not self.path.is_file():
            return ()
        uri = self.path.resolve().as_uri() + "?mode=ro"
        with closing(sqlite3.connect(uri, uri=True, timeout=0.25)) as conn:
            if not conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='locations'"
            ).fetchone():
                return ()
            return tuple(Path(row[0]) for row in conn.execute(
                "SELECT path FROM locations WHERE game_key=? ORDER BY path", (key,),
            ))

    def policy(self, key):
        if not self.path.is_file():
            return AutoPolicy()
        uri = self.path.resolve().as_uri() + "?mode=ro"
        with closing(sqlite3.connect(uri, uri=True, timeout=0.25)) as conn:
            if not conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='automatic'"
            ).fetchone():
                return AutoPolicy()
            row = conn.execute(
                "SELECT before_launch,after_exit FROM automatic WHERE game_key=?", (key,),
            ).fetchone()
        return AutoPolicy(bool(row[0]), bool(row[1])) if row else AutoPolicy()

    def set_policy(self, library, game, expected, value):
        if not isinstance(value, AutoPolicy):
            raise TypeError("Invalid automatic backup policy")
        self.path.parent.mkdir(parents=True, exist_ok=True)
        uri = self.path.resolve().as_uri() + "?mode=rwc"
        with closing(sqlite3.connect(uri, uri=True, timeout=0.25)) as conn, conn:
            conn.execute("ATTACH DATABASE ? AS library",
                         (library.path.resolve().as_uri() + "?mode=rw",))
            conn.execute("BEGIN IMMEDIATE")
            conn.execute("CREATE TABLE IF NOT EXISTS automatic "
                         "(game_key TEXT PRIMARY KEY,before_launch INTEGER NOT NULL,"
                         "after_exit INTEGER NOT NULL)")
            row = conn.execute(
                "SELECT title,executable,prefix_root FROM library.games WHERE id=? AND prefix_key=?",
                (game.id, game.prefix_key),
            ).fetchone()
            if row != (game.title, game.executable, game.prefix_root):
                raise ValueError("Game changed; review again")
            current = conn.execute(
                "SELECT before_launch,after_exit FROM automatic WHERE game_key=?", (game.prefix_key,),
            ).fetchone()
            if (AutoPolicy(bool(current[0]), bool(current[1])) if current else AutoPolicy()) != expected:
                raise ValueError("Automatic backup policy changed; review again")
            if (value.before or value.after) and (not conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='locations'"
            ).fetchone() or not conn.execute(
                "SELECT 1 FROM locations WHERE game_key=?", (game.prefix_key,),
            ).fetchone()):
                raise ValueError("Configure save locations first")
            conn.execute(
                "INSERT INTO automatic VALUES(?,?,?) ON CONFLICT(game_key) DO UPDATE SET "
                "before_launch=excluded.before_launch,after_exit=excluded.after_exit",
                (game.prefix_key, int(value.before), int(value.after)),
            )

    def retention(self, key):
        if not self.path.is_file():
            return 0
        uri = self.path.resolve().as_uri() + "?mode=ro"
        with closing(sqlite3.connect(uri, uri=True, timeout=0.25)) as conn:
            if not conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='retention'"
            ).fetchone():
                return 0
            row = conn.execute("SELECT keep FROM retention WHERE game_key=?", (key,)).fetchone()
            return row[0] if row else 0

    def set_retention(self, library, game, expected, keep):
        if type(keep) is not int or not 0 <= keep <= 50:
            raise ValueError("Invalid retention target")
        self.path.parent.mkdir(parents=True, exist_ok=True)
        uri = self.path.resolve().as_uri() + "?mode=rwc"
        with closing(sqlite3.connect(uri, uri=True, timeout=0.25)) as conn, conn:
            conn.execute("ATTACH DATABASE ? AS library",
                         (library.path.resolve().as_uri() + "?mode=rw",))
            conn.execute("BEGIN IMMEDIATE")
            conn.execute("CREATE TABLE IF NOT EXISTS retention "
                         "(game_key TEXT PRIMARY KEY,keep INTEGER NOT NULL)")
            row = conn.execute(
                "SELECT title,executable,prefix_root FROM library.games WHERE id=? AND prefix_key=?",
                (game.id, game.prefix_key),
            ).fetchone()
            if row != (game.title, game.executable, game.prefix_root):
                raise ValueError("Game changed; review again")
            row = conn.execute("SELECT keep FROM retention WHERE game_key=?", (game.prefix_key,)).fetchone()
            if (row[0] if row else 0) != expected:
                raise ValueError("Retention target changed; review again")
            conn.execute("INSERT INTO retention VALUES(?,?) ON CONFLICT(game_key) "
                         "DO UPDATE SET keep=excluded.keep", (game.prefix_key, keep))

    def save(self, library, game, expected, paths):
        """Change configuration only; removing a location never deletes data or copies."""
        values = tuple(sorted({Path(path) for path in paths}))
        if len(values) > MAX_LOCATIONS:
            raise ValueError("Too many save locations")
        for path in values:
            # Existing unavailable paths can be retained or removed, not added afresh.
            if path not in expected:
                validate_location(path, self.backup_root)
            if any(other != path and path.is_relative_to(other) for other in values):
                raise ValueError("Save locations must not overlap")
        self.path.parent.mkdir(parents=True, exist_ok=True)
        uri = self.path.resolve().as_uri() + "?mode=rwc"
        with closing(sqlite3.connect(uri, uri=True, timeout=0.25)) as conn, conn:
            conn.execute("ATTACH DATABASE ? AS library",
                         (library.path.resolve().as_uri() + "?mode=rw",))
            conn.execute("BEGIN IMMEDIATE")
            conn.execute("CREATE TABLE IF NOT EXISTS locations "
                         "(game_key TEXT NOT NULL,path TEXT NOT NULL,PRIMARY KEY(game_key,path))")
            row = conn.execute(
                "SELECT title,executable,prefix_root FROM library.games WHERE id=? AND prefix_key=?",
                (game.id, game.prefix_key),
            ).fetchone()
            if row != (game.title, game.executable, game.prefix_root):
                raise ValueError("Game changed; review again")
            current = tuple(Path(row[0]) for row in conn.execute(
                "SELECT path FROM locations WHERE game_key=? ORDER BY path", (game.prefix_key,),
            ))
            if current != tuple(expected):
                raise ValueError("Save locations changed; review again")
            conn.execute("DELETE FROM locations WHERE game_key=?", (game.prefix_key,))
            conn.executemany("INSERT INTO locations VALUES(?,?)",
                             ((game.prefix_key, str(path)) for path in values))
        return values
