import sqlite3
from contextlib import closing

import pytest

from gameunfold.storage.database import initialize
from gameunfold.storage.paths import Paths


def test_xdg(tmp_path, monkeypatch):
    for variable in ("CONFIG", "DATA", "CACHE", "STATE"):
        monkeypatch.setenv(f"XDG_{variable}_HOME", str(tmp_path / variable))
    paths = Paths.discover()
    paths.prepare()
    assert paths.config == tmp_path / "CONFIG/gameunfold"
    assert all(p.is_dir() for p in (paths.config, paths.data, paths.cache, paths.state))


def test_migration(tmp_path):
    path = tmp_path / "library.sqlite3"
    initialize(path)
    with closing(sqlite3.connect(path)) as conn, conn:
        conn.execute("INSERT INTO games (title) VALUES ('Test')")
    initialize(path)
    with closing(sqlite3.connect(path)) as conn:
        assert conn.execute("SELECT title FROM games").fetchone() == ("Test",)
        assert conn.execute("PRAGMA user_version").fetchone() == (4,)


def test_newer_schema(tmp_path):
    path = tmp_path / "library.sqlite3"
    with closing(sqlite3.connect(path)) as conn:
        conn.execute("PRAGMA user_version = 5")
    with pytest.raises(RuntimeError):
        initialize(path)


def test_migrate_legacy_v1_preserves_data(tmp_path):
    path = tmp_path / "library.sqlite3"
    with closing(sqlite3.connect(path)) as conn, conn:
        conn.execute("CREATE TABLE games (id INTEGER PRIMARY KEY, title TEXT, executable TEXT)")
        conn.execute("INSERT INTO games VALUES (1, 'Game', '/game.exe')")
        conn.execute("PRAGMA user_version = 1")
    initialize(path)
    with closing(sqlite3.connect(path)) as conn:
        row = conn.execute("SELECT title, executable, prefix_key FROM games").fetchone()
        assert row[:2] == ("Game", "/game.exe")
        assert len(row[2]) == 32
        assert conn.execute("PRAGMA user_version").fetchone() == (4,)


def test_incomplete_current_schema_is_not_recreated(tmp_path):
    path = tmp_path / "library.sqlite3"
    with closing(sqlite3.connect(path)) as conn, conn:
        conn.execute("CREATE TABLE games (title TEXT)")
        conn.execute("INSERT INTO games VALUES ('Preserve')")
        conn.execute("PRAGMA user_version = 4")
    with pytest.raises(RuntimeError, match="schema incomplete"):
        initialize(path)
    with closing(sqlite3.connect(path)) as conn:
        assert conn.execute("SELECT title FROM games").fetchone() == ("Preserve",)


def test_unknown_unversioned_database_is_untouched(tmp_path):
    path = tmp_path / "library.sqlite3"
    with closing(sqlite3.connect(path)) as conn, conn:
        conn.execute("CREATE TABLE unrelated (value TEXT)")
        conn.execute("INSERT INTO unrelated VALUES ('Preserve')")
    with pytest.raises(RuntimeError, match="Unrecognized"):
        initialize(path)
    with closing(sqlite3.connect(path)) as conn:
        assert conn.execute("SELECT value FROM unrelated").fetchone() == ("Preserve",)
        assert conn.execute("PRAGMA user_version").fetchone() == (0,)


def test_missing_index_rejected_without_modifying_data(tmp_path):
    path = tmp_path / "library.sqlite3"
    initialize(path)
    with closing(sqlite3.connect(path)) as conn, conn:
        conn.execute("INSERT INTO games (title) VALUES ('Preserve')")
        conn.execute("DROP INDEX games_prefix_key")
    with pytest.raises(RuntimeError, match="missing unique prefix index"):
        initialize(path)
    with closing(sqlite3.connect(path)) as conn:
        assert conn.execute("SELECT title FROM games").fetchone() == ("Preserve",)


@pytest.mark.parametrize("definition", [
    "CREATE UNIQUE INDEX games_prefix_key ON games(title)",
    "CREATE UNIQUE INDEX games_prefix_key ON games(prefix_key) WHERE favorite=1",
    "CREATE UNIQUE INDEX games_prefix_key ON games(prefix_key,title)",
])
def test_invalid_prefix_index_rejected(tmp_path, definition):
    path = tmp_path / "library.sqlite3"
    initialize(path)
    with closing(sqlite3.connect(path)) as conn, conn:
        conn.execute("INSERT INTO games (title) VALUES ('Preserve')")
        conn.execute("DROP INDEX games_prefix_key")
        conn.execute(definition)
    with pytest.raises(RuntimeError, match="missing unique prefix index"):
        initialize(path)
    with closing(sqlite3.connect(path)) as conn:
        assert conn.execute("SELECT title FROM games").fetchone() == ("Preserve",)
