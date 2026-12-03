import sqlite3
from contextlib import closing

import pytest

from gameunfold.library.local import Library, scan_folder
from gameunfold.storage.database import initialize


def exe(path):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"MZfixture")
    return path


def test_migrate_original_schema(tmp_path):
    database = tmp_path / "library.sqlite3"
    with closing(sqlite3.connect(database)) as conn, conn:
        conn.execute(
            "CREATE TABLE games (id INTEGER PRIMARY KEY, title TEXT NOT NULL, executable TEXT)"
        )
        conn.execute("INSERT INTO games VALUES (1, 'Existing', '/old/game.exe')")
        conn.execute("PRAGMA user_version=1")
    initialize(database)
    game, = Library(database).list()
    assert (game.id, game.title, game.executable) == (1, "Existing", "/old/game.exe")
    assert game.runner is None
    assert not game.gamemode and not game.mangohud


def test_import_edit_and_reopen(tmp_path):
    path = exe(tmp_path / "Games with spaces" / "Game.EXE")
    db = tmp_path / "library.sqlite3"
    library = Library(db)
    game_id = library.save("  Game  ", path, gamemode=True)
    game, = Library(db).list()
    assert game.title == "Game"
    assert game.executable == str(path.resolve())
    assert game.gamemode
    library.save("Renamed", path, mangohud=True, game_id=game_id)
    game, = Library(db).list()
    assert game.id == game_id
    assert game.title == "Renamed"
    assert not game.gamemode and game.mangohud


def test_duplicate_symlink(tmp_path):
    path = exe(tmp_path / "game.exe")
    alias = tmp_path / "alias.exe"
    alias.symlink_to(path)
    library = Library(tmp_path / "library.sqlite3")
    library.save("Game", path)
    with pytest.raises(ValueError, match="already"):
        library.save("Duplicate", alias)


def test_remove_is_record_only(tmp_path):
    path = exe(tmp_path / "game.exe")
    save = tmp_path / "save.dat"
    save.write_bytes(b"save")
    library = Library(tmp_path / "library.sqlite3")
    game_id = library.save("Game", path)
    library.remove(game_id)
    assert library.list() == []
    assert path.read_bytes() == b"MZfixture"
    assert save.read_bytes() == b"save"


def test_invalid_import(tmp_path):
    library = Library(tmp_path / "library.sqlite3")
    path = tmp_path / "bad.exe"
    path.write_text("not a Windows file")
    with pytest.raises(ValueError, match="signature"):
        library.save("Bad", path)
    with pytest.raises(ValueError, match="title"):
        library.save(" ", exe(tmp_path / "good.exe"))
    assert library.list() == []


def test_scan_folder(tmp_path):
    root = tmp_path / "game"
    first = exe(root / "Game.exe")
    second = exe(root / "bin" / "Other.EXE")
    (root / "bad.exe").write_text("bad")
    outside = exe(tmp_path / "outside" / "Other.exe")
    (root / "outside").symlink_to(outside.parent, target_is_directory=True)
    (root / "linked.exe").symlink_to(outside)
    assert scan_folder(root) == (sorted([first, second]), False)
    found, truncated = scan_folder(root, max_entries=1)
    assert truncated
    assert len(found) <= 1


def test_missing_file_stays_in_library(tmp_path):
    path = exe(tmp_path / "game.exe")
    library = Library(tmp_path / "library.sqlite3")
    library.save("Game", path)
    path.unlink()
    assert len(library.list()) == 1
    assert library.list()[0].executable == str(path)


@pytest.mark.parametrize("field,value", [
    ("title", "Renamed"), ("cover", "/cover.png"), ("favorite", True),
    ("play_seconds", 60), ("last_played", 123), ("last_log", "/log"),
])
def test_launch_record_ignores_presentation_and_telemetry(field, value):
    from dataclasses import replace

    from gameunfold.library.local import Game, same_launch_record

    game = Game(1, "Game", "/game.exe", None, False, False, "key", None)
    assert same_launch_record(game, replace(game, **{field: value}))


@pytest.mark.parametrize("field,value", [
    ("id", 2), ("executable", "/other.exe"), ("runner", "/proton"),
    ("gamemode", True), ("mangohud", True), ("prefix_key", "other"),
    ("prefix_root", "/prefix"), ("gpu", "system"), ("arguments", "--other"),
])
def test_launch_record_rejects_changed_launch_settings(field, value):
    from dataclasses import replace

    from gameunfold.library.local import Game, same_launch_record

    game = Game(1, "Game", "/game.exe", None, False, False, "key", None)
    assert not same_launch_record(game, replace(game, **{field: value}))
    assert not same_launch_record(game, None)
