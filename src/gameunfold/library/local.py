"""Local library records; imports never move, copy, execute or delete game files."""
import re
import shlex
import sqlite3
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path
from uuid import uuid4

from gameunfold.runners.proton import valid_proton
from gameunfold.storage.database import initialize


@dataclass(frozen=True)
class Game:
    id: int
    title: str
    executable: str | None
    runner: str | None
    gamemode: bool
    mangohud: bool
    prefix_key: str
    prefix_root: str | None
    cover: str | None = None
    favorite: bool = False
    gpu: str | None = None
    arguments: str = ""
    play_seconds: int = 0
    last_played: int | None = None
    last_log: str | None = None


def same_launch_record(expected: Game, current: Game | None) -> bool:
    """Compare launch identity and settings, not mutable library presentation or telemetry."""
    if current is None:
        return False
    fields = ("id", "executable", "runner", "gamemode", "mangohud",
              "prefix_key", "prefix_root", "gpu", "arguments")
    return all(getattr(expected, field) == getattr(current, field) for field in fields)


def parse_arguments(value: str) -> tuple[str, ...]:
    if len(value) > 8192 or "\x00" in value:
        raise ValueError("Invalid launch arguments")
    return tuple(shlex.split(value))


def filter_games(games, query="", favorites=False, order="title"):
    query = query.casefold().strip()
    result = [
        g for g in games if query in g.title.casefold() and (not favorites or g.favorite)
    ]
    if order == "recent":
        return sorted(result, key=lambda g: (-(g.last_played or 0), g.title.casefold(), g.id))
    if order == "time":
        return sorted(result, key=lambda g: (-g.play_seconds, g.title.casefold(), g.id))
    return sorted(result, key=lambda g: (g.title.casefold(), g.id))


def validate_exe(path: Path) -> Path:
    path = path.resolve(strict=True)
    if path.suffix.lower() != ".exe" or not path.is_file():
        raise ValueError("Select a Windows EXE file")
    with path.open("rb") as handle:
        if handle.read(2) != b"MZ":
            raise ValueError("File does not have a Windows executable signature")
    return path


def fields(title, executable, runner, gamemode, mangohud):
    title = title.strip()
    if not title:
        raise ValueError("Game title is required")
    exe = validate_exe(Path(executable))
    proton = None
    if runner:
        proton = Path(runner).resolve(strict=True)
        if not valid_proton(proton):
            raise ValueError("Invalid Proton directory")
    return title, str(exe), str(proton) if proton else None, int(gamemode), int(mangohud)


class Library:
    def __init__(self, path: Path):
        self.path = path

    def prepare(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        initialize(self.path)

    def list(self) -> list[Game]:
        self.prepare()
        with closing(sqlite3.connect(self.path)) as conn:
            rows = conn.execute(
                "SELECT id,title,executable,runner,gamemode,mangohud,prefix_key,prefix_root, "
                "cover,favorite,gpu,arguments,play_seconds,last_played,last_log "
                "FROM games ORDER BY title COLLATE NOCASE,id"
            ).fetchall()
        return [
            Game(*r[:4], bool(r[4]), bool(r[5]), *r[6:9], bool(r[9]), *r[10:]) for r in rows
        ]

    def save(
        self, title, executable, runner=None, gamemode=False, mangohud=False, game_id=None,
        *, gpu=None, arguments=None,
    ):
        values = fields(title, executable, runner, gamemode, mangohud)
        if arguments is not None:
            parse_arguments(arguments)
        if (
            gpu is not None and gpu not in ("", "auto", "system")
            and not re.fullmatch(r"[0-9a-f]{4}:[0-9a-f]{2}:[0-9a-f]{2}\.[0-7]", gpu)
        ):
            raise ValueError("Invalid GPU selection")
        self.prepare()
        with closing(sqlite3.connect(self.path)) as conn, conn:
            conn.execute("BEGIN IMMEDIATE")
            rows = conn.execute("SELECT id,executable FROM games").fetchall()
            for existing_id, existing in rows:
                if existing_id == game_id or not existing:
                    continue
                try:
                    same = Path(existing).resolve() == Path(values[1])
                except (OSError, RuntimeError):
                    same = existing == values[1]
                if same:
                    raise ValueError("This executable is already in the library")
            if game_id is None:
                cursor = conn.execute(
                    "INSERT INTO games(title,executable,runner,gamemode,mangohud,prefix_key, "
                    "gpu,arguments) VALUES(?,?,?,?,?,?,?,?)",
                    (*values, uuid4().hex, gpu or None, arguments or ""),
                )
                return cursor.lastrowid
            cursor = conn.execute(
                "UPDATE games SET title=?,executable=?,runner=?,gamemode=?,mangohud=? WHERE id=?",
                (*values, game_id),
            )
            if cursor.rowcount != 1:
                raise ValueError("Game record no longer exists")
            if gpu is not None:
                conn.execute("UPDATE games SET gpu=? WHERE id=?", (gpu or None, game_id))
            if arguments is not None:
                conn.execute("UPDATE games SET arguments=? WHERE id=?", (arguments, game_id))
            return game_id

    def set_tools(self, game_id, prefix_key, gamemode, mangohud):
        """Update only the two per-game tool flags."""
        self.prepare()
        with closing(sqlite3.connect(self.path)) as conn, conn:
            cursor = conn.execute(
                "UPDATE games SET gamemode=?,mangohud=? WHERE id=? AND prefix_key=?",
                (bool(gamemode), bool(mangohud), game_id, prefix_key),
            )
            if cursor.rowcount != 1:
                raise ValueError("Game record no longer exists")

    def adopt_installation(self, title, executable, runner, prefix_root, key):
        """Insert a new game with its already-created installation identity."""
        values = fields(title, executable, runner, False, False)
        root = Path(prefix_root).resolve(strict=True)
        if not root.is_dir() or not re.fullmatch(r"[a-f0-9]{32}", key):
            raise ValueError("Invalid installation prefix identity")
        self.prepare()
        with closing(sqlite3.connect(self.path)) as conn, conn:
            conn.execute("BEGIN IMMEDIATE")
            for existing, existing_key in conn.execute(
                "SELECT executable,prefix_key FROM games"
            ):
                if existing_key == key:
                    raise ValueError("This installation is already in the library")
                if existing:
                    try:
                        same = Path(existing).resolve() == Path(values[1])
                    except (OSError, RuntimeError):
                        same = existing == values[1]
                    if same:
                        raise ValueError("This executable is already in the library")
            cursor = conn.execute(
                "INSERT INTO games(title,executable,runner,gamemode,mangohud,prefix_key,"
                "prefix_root,gpu,arguments) VALUES(?,?,?,?,?,?,?,?,?)",
                (*values, key, str(root), None, ""),
            )
            return cursor.lastrowid

    def select_runner(self, game, runner):
        """Change only the runner if the launch configuration is still current."""
        runner = Path(runner).resolve(strict=True)
        if not valid_proton(runner):
            raise ValueError("Selected Proton installation is unavailable")
        self.prepare()
        with closing(sqlite3.connect(self.path)) as conn, conn:
            conn.execute("BEGIN IMMEDIATE")
            cursor = conn.execute(
                "UPDATE games SET runner=? WHERE id=? AND prefix_key=? AND executable IS ? "
                "AND runner IS ? AND prefix_root IS ? AND gpu IS ? AND arguments=? "
                "AND gamemode=? AND mangohud=?",
                (str(runner), game.id, game.prefix_key, game.executable, game.runner,
                 game.prefix_root, game.gpu, game.arguments, int(game.gamemode),
                 int(game.mangohud)),
            )
            if cursor.rowcount != 1:
                raise ValueError("Game launch configuration changed; recommend again")

    def set_favorite(self, key: str, favorite: bool):
        self.prepare()
        with closing(sqlite3.connect(self.path)) as conn, conn:
            conn.execute("UPDATE games SET favorite=? WHERE prefix_key=?", (int(favorite), key))

    def set_cover(self, key: str, path: Path | None):
        if path is not None:
            path = path.resolve(strict=True)
            if not path.is_file() or path.stat().st_size > 20 * 1024**2:
                raise ValueError("Cover file unavailable or larger than 20 MiB")
        self.prepare()
        with closing(sqlite3.connect(self.path)) as conn, conn:
            conn.execute("UPDATE games SET cover=? WHERE prefix_key=?",
                         (str(path) if path else None, key))

    def record_session(self, key: str, seconds: int, started: int, log: Path):
        if seconds < 0 or started < 0:
            raise ValueError("Invalid session timing")
        self.prepare()
        with closing(sqlite3.connect(self.path)) as conn, conn:
            conn.execute(
                "UPDATE games SET play_seconds=play_seconds+?, "
                "last_log=CASE WHEN last_played IS NULL OR last_played<=? "
                "THEN ? ELSE last_log END, "
                "last_played=MAX(COALESCE(last_played,0),?) WHERE prefix_key=?",
                (seconds, started, str(log), started, key),
            )

    def set_prefix_root(self, game_id: int, root: Path):
        root = root.resolve(strict=True)
        if not root.is_dir():
            raise ValueError("Select an existing directory")
        self.prepare()
        with closing(sqlite3.connect(self.path)) as conn, conn:
            cursor = conn.execute("UPDATE games SET prefix_root=? WHERE id=?", (str(root), game_id))
            if cursor.rowcount != 1:
                raise ValueError("Game record no longer exists")

    def remove(self, game_id: int):
        self.prepare()
        with closing(sqlite3.connect(self.path)) as conn, conn:
            conn.execute("DELETE FROM games WHERE id=?", (game_id,))


def scan_folder(folder: Path, *, max_depth=4, max_entries=10000, max_results=200):
    """Bounded directory traversal; never follows directory or file symlinks."""
    base = folder.resolve(strict=True)
    if not base.is_dir():
        raise ValueError("Select a game directory")
    pending = [(base, 0)]
    found = []
    visited = 0
    truncated = False
    while pending:
        directory, depth = pending.pop()
        try:
            entries = directory.iterdir()
            for path in entries:
                visited += 1
                if visited > max_entries or len(found) >= max_results:
                    return sorted(found), True
                try:
                    if path.is_symlink():
                        continue
                    if path.is_dir():
                        if depth < max_depth:
                            pending.append((path, depth + 1))
                        else:
                            truncated = True
                    elif path.suffix.lower() == ".exe":
                        found.append(validate_exe(path))
                except (OSError, ValueError, RuntimeError):
                    continue
        except OSError:
            truncated = True
    return sorted(found), truncated
