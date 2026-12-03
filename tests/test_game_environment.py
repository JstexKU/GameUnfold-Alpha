import sqlite3
from types import SimpleNamespace

import pytest

from gameunfold.library.environment import (
    EnvironmentVariable,
    GameEnvironment,
    launch_environment,
    validate_environment,
)


@pytest.mark.parametrize("name", ["", "1VAR", "A=B", "A B", "A-B"])
def test_invalid_name(name):
    with pytest.raises(ValueError):
        EnvironmentVariable(name, "value")


def test_validation():
    entry = EnvironmentVariable("DXVK_HUD", "fps", False)
    assert validate_environment([entry]) == (entry,)
    with pytest.raises(ValueError):
        validate_environment([entry, entry])
    with pytest.raises(ValueError):
        EnvironmentVariable("TEST", "\x00")


def test_launch_environment():
    assert launch_environment([
        EnvironmentVariable("DXVK_HUD", "fps"),
        EnvironmentVariable("PATH", "/tmp", False),
    ]) == {"DXVK_HUD": "fps"}


@pytest.mark.parametrize("name", ["PATH", "LD_PRELOAD", "WINEPREFIX", "GAMEID", "PROTONPATH"])
def test_reserved_environment(name):
    with pytest.raises(ValueError, match="Unsupported"):
        launch_environment([EnvironmentVariable(name, "value")])


def test_environment_persistence(tmp_path):
    library = SimpleNamespace(path=tmp_path / "library.sqlite3")
    with sqlite3.connect(library.path) as conn:
        conn.execute("CREATE TABLE games (id INTEGER, prefix_key TEXT, executable TEXT)")
        conn.execute("INSERT INTO games VALUES (1, 'alpha', '/game.exe')")
    game = SimpleNamespace(id=1, prefix_key="alpha", executable="/game.exe")
    store = GameEnvironment(tmp_path / "environment.sqlite3")
    entries = (EnvironmentVariable("DXVK_HUD", "fps"), EnvironmentVariable("TEST", "", False))
    assert store.get("alpha") == ()
    store.save(library, game, (), entries)
    assert GameEnvironment(store.path).get("alpha") == entries
    assert store.get("beta") == ()
    with pytest.raises(ValueError, match="Environment changed"):
        store.save(library, game, (), ())
    store.save(library, game, entries, ())
    assert store.get("alpha") == ()

def test_corrupt_environment_is_rejected(tmp_path):
    store = GameEnvironment(tmp_path / "env.sqlite3")
    with sqlite3.connect(store.path) as conn:
        conn.execute("CREATE TABLE environment (game_key TEXT PRIMARY KEY, entries TEXT NOT NULL)")
        conn.execute("INSERT INTO environment VALUES ('a', ?)", ('{"DXVK_HUD": "fps"}',))
    with pytest.raises(ValueError, match="Invalid stored"):
        store.get("a")


def test_remove_cleans_environment_but_keeps_other_game(tmp_path):
    from gameunfold.library.local import Library
    library = Library(tmp_path / "library.sqlite3")
    paths = [tmp_path / "one.exe", tmp_path / "two.exe"]
    for path in paths:
        path.write_bytes(b"MZfixture")
        library.save(path.stem, path)
    first, second = library.list()
    store = GameEnvironment(library.path.with_suffix(".environment.sqlite3"))
    store.save(library, first, (), (EnvironmentVariable("DXVK_HUD", "fps"),))
    store.save(library, second, (), (EnvironmentVariable("DXVK_HUD", "full"),))
    store.remove(library, first)
    assert [g.id for g in library.list()] == [second.id]
    assert store.get(first.prefix_key) == ()
    assert store.get(second.prefix_key) == (EnvironmentVariable("DXVK_HUD", "full"),)
    assert all(path.exists() for path in paths)


def test_remove_rejects_stale_record_without_deleting(tmp_path):
    from dataclasses import replace

    from gameunfold.library.local import Library
    library = Library(tmp_path / "library.sqlite3")
    exe = tmp_path / "one.exe"
    exe.write_bytes(b"MZfixture")
    library.save("one", exe)
    game, = library.list()
    store = GameEnvironment(library.path.with_suffix(".environment.sqlite3"))
    store.save(library, game, (), (EnvironmentVariable("DXVK_HUD", "fps"),))
    with pytest.raises(ValueError, match="Game changed"):
        store.remove(library, replace(game, executable="/wrong.exe"))
    assert library.list()
    assert store.get(game.prefix_key)


def test_environment_is_not_in_library_backup(tmp_path):
    from gameunfold.library.local import Library
    library = Library(tmp_path / "library.sqlite3")
    exe = tmp_path / "game.exe"
    exe.write_bytes(b"MZfixture")
    library.save("game", exe)
    game, = library.list()
    store = GameEnvironment(library.path.with_suffix(".environment.sqlite3"))
    store.save(library, game, (), (EnvironmentVariable("WINEDLLOVERRIDES", "winmm=n,b"),))
    backup = tmp_path / "backup.sqlite3"
    with sqlite3.connect(library.path) as source, sqlite3.connect(backup) as destination:
        source.backup(destination)
    assert b"winmm=n,b" not in backup.read_bytes()
    assert store.get(game.prefix_key)[0].value == "winmm=n,b"


def test_diagnostic_levels_are_explicitly_validated():
    entries = (EnvironmentVariable("DXVK_LOG_LEVEL", "info"), EnvironmentVariable("VKD3D_DEBUG", "warn"))
    assert launch_environment(entries) == {"DXVK_LOG_LEVEL": "info", "VKD3D_DEBUG": "warn"}
    for entry in (
        EnvironmentVariable("DXVK_LOG_LEVEL", "info,trace"),
        EnvironmentVariable("VKD3D_DEBUG", "trace"),
        EnvironmentVariable("DXVK_LOG_PATH", "/tmp/logs"),
    ):
        with pytest.raises(ValueError):
            launch_environment((entry,))
