"""Per-game local metadata overrides, independent of provider identity and language."""
import sqlite3
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class LocalMetadata:
    description: str = ""
    developers: str = ""
    publishers: str = ""
    genres: str = ""
    release_date: str = ""

    def __post_init__(self):
        for name, limit in (("description", 3000), ("developers", 400),
                            ("publishers", 400), ("genres", 400), ("release_date", 100)):
            value = getattr(self, name)
            if not isinstance(value, str):
                raise TypeError("Metadata fields must be text")
            if len(value) > limit or any(
                (ord(char) < 32 and char not in "\n\t") or ord(char) == 127 for char in value
            ):
                raise ValueError(f"Invalid metadata field: {name}")
            object.__setattr__(self, name, value.strip())


def effective(local, remote):
    local = local or LocalMetadata()
    return LocalMetadata(
        local.description or (remote.description if remote else ""),
        local.developers or (", ".join(remote.developers)[:400] if remote else ""),
        local.publishers or (", ".join(remote.publishers)[:400] if remote else ""),
        local.genres or (", ".join(remote.genres)[:400] if remote else ""),
        local.release_date or (remote.release_date if remote else ""),
    )


class ManualMetadata:
    def __init__(self, path):
        self.path = Path(path)

    def all(self):
        if not self.path.is_file():
            return {}
        with closing(sqlite3.connect(self.path.resolve().as_uri() + "?mode=ro", uri=True)) as conn:
            if not conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='local'"
            ).fetchone():
                return {}
            return {row[0]: LocalMetadata(*row[1:]) for row in conn.execute(
                "SELECT game_key,description,developers,publishers,genres,release_date FROM local"
            )}

    def save(self, library, game, expected, value):
        if not isinstance(value, LocalMetadata):
            raise TypeError("Invalid local metadata")
        self.path.parent.mkdir(parents=True, exist_ok=True)
        uri = self.path.resolve().as_uri() + "?mode=rwc"
        with closing(sqlite3.connect(uri, uri=True, timeout=0.25)) as conn, conn:
            conn.execute("ATTACH DATABASE ? AS library",
                         (library.path.resolve().as_uri() + "?mode=rw",))
            conn.execute("BEGIN IMMEDIATE")
            conn.execute(
                "CREATE TABLE IF NOT EXISTS local (game_key TEXT PRIMARY KEY, "
                "description TEXT NOT NULL, developers TEXT NOT NULL, publishers TEXT NOT NULL, "
                "genres TEXT NOT NULL, release_date TEXT NOT NULL)"
            )
            row = conn.execute(
                "SELECT title,executable FROM library.games WHERE id=? AND prefix_key=?",
                (game.id, game.prefix_key),
            ).fetchone()
            if row != (game.title, game.executable):
                raise ValueError("Game changed; review again")
            row = conn.execute(
                "SELECT description,developers,publishers,genres,release_date FROM local "
                "WHERE game_key=?", (game.prefix_key,),
            ).fetchone()
            if (LocalMetadata(*row) if row else LocalMetadata()) != expected:
                raise ValueError("Local metadata changed; review again")
            if value == LocalMetadata():
                conn.execute("DELETE FROM local WHERE game_key=?", (game.prefix_key,))
            else:
                conn.execute(
                    "INSERT INTO local VALUES(?,?,?,?,?,?) ON CONFLICT(game_key) DO UPDATE SET "
                    "description=excluded.description,developers=excluded.developers,"
                    "publishers=excluded.publishers,genres=excluded.genres,"
                    "release_date=excluded.release_date",
                    (game.prefix_key, value.description, value.developers, value.publishers,
                     value.genres, value.release_date),
                )
