"""Persistent Steam references, independent of local executable and prefix records."""
import sqlite3
from contextlib import closing
from pathlib import Path

from gameunfold.library.steam import SteamGame, app_from_manifest


def revalidate(game):
    if not isinstance(game, SteamGame):
        raise TypeError("Expected a Steam application record")
    if type(game.app_id) is not int or not 1 <= game.app_id <= 2**32 - 1:
        raise ValueError("Invalid Steam AppID")
    library = game.library
    if not library.is_absolute() or library.resolve(strict=True) != library:
        raise ValueError("Steam library path changed")
    apps = library / "steamapps"
    if apps.resolve(strict=True) != apps:
        raise ValueError("Steam library directory changed")
    current = app_from_manifest(apps / f"appmanifest_{game.app_id}.acf", library, str(game.app_id))
    if current != game:
        raise ValueError("Steam installation changed; scan again")
    return current


class SteamRecords:
    def __init__(self, path):
        self.path = Path(path)

    def list(self):
        if not self.path.exists():
            return ()
        with closing(sqlite3.connect(self.path.resolve().as_uri() + "?mode=ro",
                                     uri=True, timeout=0.25)) as conn:
            rows = conn.execute(
                "SELECT app_id,name,directory,library FROM steam_games ORDER BY name COLLATE NOCASE,app_id"
            ).fetchall()
        return tuple(SteamGame(app_id, name, Path(directory), Path(library))
                     for app_id, name, directory, library in rows)

    def add(self, game):
        game = revalidate(game)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(self.path, timeout=0.25)) as conn, conn:
            conn.execute("BEGIN IMMEDIATE")
            conn.execute(
                "CREATE TABLE IF NOT EXISTS steam_games ("
                "app_id INTEGER PRIMARY KEY CHECK(app_id BETWEEN 1 AND 4294967295),"
                "name TEXT NOT NULL,directory TEXT NOT NULL,library TEXT NOT NULL)"
            )
            row = conn.execute(
                "SELECT name,directory,library FROM steam_games WHERE app_id=?", (game.app_id,),
            ).fetchone()
            if row is not None:
                if row != (game.name, str(game.directory), str(game.library)):
                    raise ValueError("Steam AppID already registered at another installation; remove reference first")
                return False
            conn.execute("INSERT INTO steam_games VALUES(?,?,?,?)",
                         (game.app_id, game.name, str(game.directory), str(game.library)))
            return True

    def remove(self, game):
        if not isinstance(game, SteamGame):
            raise TypeError("Expected a Steam application record")
        if not self.path.exists():
            return False
        with closing(sqlite3.connect(self.path, timeout=0.25)) as conn, conn:
            cursor = conn.execute(
                "DELETE FROM steam_games WHERE app_id=? AND name=? AND directory=? AND library=?",
                (game.app_id, game.name, str(game.directory), str(game.library)),
            )
            return cursor.rowcount == 1
