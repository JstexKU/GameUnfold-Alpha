import sqlite3
from contextlib import closing
from pathlib import Path
from uuid import uuid4

SCHEMA_VERSION = 4
REQUIRED_COLUMNS = {
    "id", "title", "executable", "runner", "gamemode", "mangohud",
    "prefix_key", "prefix_root", "cover", "favorite", "gpu", "arguments",
    "play_seconds", "last_played", "last_log",
}


def check_integrity(conn):
    if conn.execute("PRAGMA quick_check(1)").fetchone() != ("ok",):
        raise RuntimeError("Library database integrity check failed; preserve the original file")


def check_schema(conn):
    columns = {row[1] for row in conn.execute("PRAGMA table_info(games)")}
    if not REQUIRED_COLUMNS <= columns:
        raise RuntimeError("Library database schema incomplete; preserve the original file")
    if not any(row[1] == "games_prefix_key" and row[2] and not row[4]
               for row in conn.execute("PRAGMA index_list(games)")) or [
        row[2] for row in conn.execute("PRAGMA index_info(games_prefix_key)")
    ] != ["prefix_key"]:
        raise RuntimeError("Library database missing unique prefix index")


def initialize(path: Path):
    with closing(sqlite3.connect(path)) as conn, conn:
        conn.execute("BEGIN IMMEDIATE")
        version = conn.execute("PRAGMA user_version").fetchone()[0]
        if version > SCHEMA_VERSION:
            raise RuntimeError("Database schema is newer than this application")
        migrating = version < SCHEMA_VERSION
        if migrating:
            check_integrity(conn)
        if version == 0:
            tables = {row[0] for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"
            )}
            if tables and tables != {"games"}:
                raise RuntimeError("Unrecognized unversioned library database")
            if tables and {row[1] for row in conn.execute("PRAGMA table_info(games)")} != {
                "id", "title", "executable",
            }:
                raise RuntimeError("Unrecognized unversioned games schema")
            conn.execute(
                "CREATE TABLE IF NOT EXISTS games "
                "(id INTEGER PRIMARY KEY, title TEXT NOT NULL, executable TEXT)"
            )
            version = 1
        if version == 1:
            conn.execute("ALTER TABLE games ADD COLUMN runner TEXT")
            conn.execute("ALTER TABLE games ADD COLUMN gamemode INTEGER NOT NULL DEFAULT 0")
            conn.execute("ALTER TABLE games ADD COLUMN mangohud INTEGER NOT NULL DEFAULT 0")
            version = 2
        if version == 2:
            conn.execute("ALTER TABLE games ADD COLUMN prefix_key TEXT")
            conn.execute("ALTER TABLE games ADD COLUMN prefix_root TEXT")
            for (game_id,) in conn.execute("SELECT id FROM games").fetchall():
                conn.execute("UPDATE games SET prefix_key=? WHERE id=?", (uuid4().hex, game_id))
            conn.execute("CREATE UNIQUE INDEX games_prefix_key ON games(prefix_key)")
            version = 3
        if version == 3:
            conn.execute("ALTER TABLE games ADD COLUMN cover TEXT")
            conn.execute("ALTER TABLE games ADD COLUMN favorite INTEGER NOT NULL DEFAULT 0")
            conn.execute("ALTER TABLE games ADD COLUMN gpu TEXT")
            conn.execute("ALTER TABLE games ADD COLUMN arguments TEXT NOT NULL DEFAULT ''")
            conn.execute("ALTER TABLE games ADD COLUMN play_seconds INTEGER NOT NULL DEFAULT 0")
            conn.execute("ALTER TABLE games ADD COLUMN last_played INTEGER")
            conn.execute("ALTER TABLE games ADD COLUMN last_log TEXT")
            conn.execute("PRAGMA user_version = 4")
        check_schema(conn)
        if migrating:
            check_integrity(conn)
