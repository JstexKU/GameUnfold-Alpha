"""Validated per-game environment settings; no process execution."""
import json
import re
import sqlite3
from contextlib import closing
from dataclasses import asdict, dataclass
from pathlib import Path


@dataclass(frozen=True)
class EnvironmentVariable:
    name: str
    value: str
    enabled: bool = True

    def __post_init__(self):
        if not isinstance(self.name, str) or not re.fullmatch(
            r"[A-Za-z_][A-Za-z0-9_]{0,127}", self.name
        ):
            raise ValueError("Invalid environment variable name")
        if not isinstance(self.value, str) or len(self.value) > 8192 or "\x00" in self.value:
            raise ValueError("Invalid environment variable value")
        if type(self.enabled) is not bool:
            raise ValueError("Invalid environment variable state")


def validate_environment(entries):
    entries = tuple(entries)
    if len(entries) > 128 or any(not isinstance(entry, EnvironmentVariable) for entry in entries):
        raise ValueError("Invalid environment entries")
    if len({entry.name for entry in entries}) != len(entries):
        raise ValueError("Duplicate environment variable")
    return entries


# Explicit allowlist: do not expose runtime, loader, prefix or wrapper controls.
COMPATIBILITY_KEYS = frozenset({
    "WINEDLLOVERRIDES", "DXVK_HUD", "DXVK_ASYNC",
    "PROTON_USE_WINED3D", "PROTON_NO_ESYNC", "PROTON_NO_FSYNC",
    "PROTON_NO_NTSYNC", "PROTON_ENABLE_NVAPI", "PROTON_HIDE_NVIDIA_GPU",
    "PROTON_ENABLE_WAYLAND", "PROTON_ENABLE_HDR",
})


DIAGNOSTIC_LEVELS = {
    "DXVK_LOG_LEVEL": frozenset({"none", "error", "warn", "info", "debug"}),
    "VKD3D_DEBUG": frozenset({"none", "err", "info", "fixme", "warn"}),
}


def launch_environment(entries):
    result = {}
    for entry in validate_environment(entries):
        if not entry.enabled:
            continue
        if entry.name in DIAGNOSTIC_LEVELS:
            if entry.value not in DIAGNOSTIC_LEVELS[entry.name]:
                raise ValueError(f"Invalid diagnostic level: {entry.name}")
        elif entry.name not in COMPATIBILITY_KEYS:
            raise ValueError(f"Unsupported launch environment variable: {entry.name}")
        result[entry.name] = entry.value
    return result


class GameEnvironment:
    def __init__(self, path):
        self.path = Path(path)

    def get(self, game_key):
        if not self.path.is_file():
            return ()
        with closing(sqlite3.connect(self.path.resolve().as_uri() + "?mode=ro", uri=True)) as conn:
            if not conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='environment'"
            ).fetchone():
                return ()
            row = conn.execute(
                "SELECT entries FROM environment WHERE game_key=?", (game_key,)
            ).fetchone()
            return self.decode(row)

    @staticmethod
    def decode(row):
        if not row:
            return ()
        try:
            data = json.loads(row[0])
            if not isinstance(data, list):
                raise TypeError("Invalid environment entries")
            return validate_environment(EnvironmentVariable(**entry) for entry in data)
        except (TypeError, KeyError, ValueError) as error:
            raise ValueError("Invalid stored environment entries") from error

    def save(self, library, game, expected, entries):
        entries = validate_environment(entries)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(self.path.resolve().as_uri() + "?mode=rwc", uri=True, timeout=0.25)) as conn, conn:
            conn.execute("ATTACH DATABASE ? AS library",
                         (library.path.resolve().as_uri() + "?mode=rw",))
            conn.execute("BEGIN IMMEDIATE")
            conn.execute("CREATE TABLE IF NOT EXISTS environment "
                         "(game_key TEXT PRIMARY KEY, entries TEXT NOT NULL)")
            row = conn.execute(
                "SELECT executable FROM library.games WHERE id=? AND prefix_key=?",
                (game.id, game.prefix_key),
            ).fetchone()
            if row != (game.executable,):
                raise ValueError("Game changed; review again")
            row = conn.execute("SELECT entries FROM environment WHERE game_key=?",
                               (game.prefix_key,)).fetchone()
            if self.decode(row) != validate_environment(expected):
                raise ValueError("Environment changed; review again")
            if entries:
                conn.execute("INSERT INTO environment VALUES(?,?) ON CONFLICT(game_key) "
                             "DO UPDATE SET entries=excluded.entries",
                             (game.prefix_key, json.dumps([asdict(entry) for entry in entries])))
            else:
                conn.execute("DELETE FROM environment WHERE game_key=?", (game.prefix_key,))

    def remove(self, library, game):
        """Delete the library record and its environment atomically."""
        library.prepare()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(self.path.resolve().as_uri() + "?mode=rwc", uri=True, timeout=0.25)) as conn, conn:
            conn.execute("ATTACH DATABASE ? AS library",
                         (library.path.resolve().as_uri() + "?mode=rw",))
            conn.execute("BEGIN IMMEDIATE")
            row = conn.execute(
                "SELECT executable FROM library.games WHERE id=? AND prefix_key=?",
                (game.id, game.prefix_key),
            ).fetchone()
            if row != (game.executable,):
                raise ValueError("Game changed; review again")
            conn.execute("DELETE FROM library.games WHERE id=? AND prefix_key=?",
                         (game.id, game.prefix_key))
            if conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='environment'"
            ).fetchone():
                conn.execute("DELETE FROM environment WHERE game_key=?", (game.prefix_key,))
