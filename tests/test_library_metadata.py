import sqlite3
from contextlib import closing

import pytest

from gameunfold.library.local import Library, filter_games, parse_arguments
from gameunfold.storage.database import initialize


def add(library, folder, name, **kwargs):
    path = folder / f"{name}.exe"
    path.write_bytes(b"MZ")
    library.save(name, path, **kwargs)
    return next(g for g in library.list() if g.title == name)


def test_schema3_preserves_prefix_and_settings(tmp_path):
    path = tmp_path / "library.sqlite3"
    with closing(sqlite3.connect(path)) as conn, conn:
        conn.execute(
            "CREATE TABLE games (id INTEGER PRIMARY KEY,title TEXT NOT NULL,executable TEXT,"
            "runner TEXT,gamemode INTEGER NOT NULL DEFAULT 0,mangohud INTEGER NOT NULL DEFAULT 0,"
            "prefix_key TEXT,prefix_root TEXT)"
        )
        conn.execute("CREATE UNIQUE INDEX games_prefix_key ON games(prefix_key)")
        conn.execute(
            "INSERT INTO games VALUES (1,'Old','/game.exe','/runner',1,0,?, '/storage')",
            ("a" * 32,),
        )
        conn.execute("PRAGMA user_version=3")
    initialize(path)
    game, = Library(path).list()
    assert game.prefix_key == "a" * 32
    assert game.prefix_root == "/storage"
    assert game.runner == "/runner" and game.gamemode
    assert game.play_seconds == 0 and game.gpu is None and not game.favorite


def test_metadata_and_filters(tmp_path):
    library = Library(tmp_path / "library.sqlite3")
    alpha = add(library, tmp_path, "Alpha", gpu="0000:07:00.0", arguments='-x "a b"')
    beta = add(library, tmp_path, "Бета")
    image = tmp_path / "cover.png"
    image.write_bytes(b"fixture")
    library.set_cover(alpha.prefix_key, image)
    library.set_favorite(alpha.prefix_key, True)
    library.record_session(beta.prefix_key, 20, 200, tmp_path / "beta.log")
    games = library.list()
    a, = filter_games(games, "ALPHA", True)
    assert a.cover == str(image)
    assert a.gpu == "0000:07:00.0"
    assert a.arguments == '-x "a b"'
    assert filter_games(games, "БЕТА")[0].id == beta.id
    assert filter_games(games, order="recent")[0].id == beta.id
    assert filter_games(games, order="time")[0].id == beta.id
    library.set_cover(alpha.prefix_key, None)
    library.set_favorite(alpha.prefix_key, False)
    assert not filter_games(library.list(), favorites=True)
    assert image.exists()


def test_session_accumulates_and_does_not_update_reimport(tmp_path):
    library = Library(tmp_path / "library.sqlite3")
    game = add(library, tmp_path, "Game")
    latest = tmp_path / "latest.log"
    library.record_session(game.prefix_key, 12, 300, latest)
    library.record_session(game.prefix_key, 8, 200, tmp_path / "older.log")
    stored, = library.list()
    assert stored.play_seconds == 20
    assert stored.last_played == 300
    assert stored.last_log == str(latest)
    library.remove(game.id)
    add(library, tmp_path, "Game")
    library.record_session(game.prefix_key, 30, 400, latest)
    assert library.list()[0].play_seconds == 0


def test_arguments_are_tokens_and_gpu_validated(tmp_path):
    assert parse_arguments('-x "a b" ; echo test') == ("-x", "a b", ";", "echo", "test")
    with pytest.raises(ValueError):
        parse_arguments('"unterminated')
    with pytest.raises(ValueError):
        parse_arguments("a\x00b")
    library = Library(tmp_path / "library.sqlite3")
    with pytest.raises(ValueError, match="GPU"):
        add(library, tmp_path, "Bad", gpu="synthetic")


def test_edit_preserves_stats_and_metadata(tmp_path):
    library = Library(tmp_path / "library.sqlite3")
    game = add(library, tmp_path, "Game", gpu="auto", arguments="-old")
    library.set_favorite(game.prefix_key, True)
    library.record_session(game.prefix_key, 60, 100, tmp_path / "launch.log")
    library.save("Renamed", game.executable, game_id=game.id, gpu="", arguments="-new")
    current, = library.list()
    assert current.prefix_key == game.prefix_key
    assert current.favorite and current.play_seconds == 60
    assert current.gpu is None and current.arguments == "-new"
