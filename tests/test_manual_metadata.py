import sqlite3
from contextlib import closing
from dataclasses import replace

import pytest

from gameunfold.library.local import Library
from gameunfold.library.manual_metadata import LocalMetadata, ManualMetadata, effective
from gameunfold.library.metadata import Metadata, MetadataCache


def remote():
    return Metadata(42, "english", "Steam title", "Steam description", ("Studio",),
                    ("Publisher",), ("Action",), "2020", None)


def test_manual_priority_and_fallback():
    override = LocalMetadata(description="My description", genres="My genre")
    result = effective(override, remote())
    assert result.description == "My description"
    assert result.genres == "My genre" and result.developers == "Studio"
    assert effective(override, None) == override
    assert effective(None, remote()).description == "Steam description"


def test_store_is_game_scoped_and_preserves_settings(tmp_path):
    exe = tmp_path / "game.exe"
    exe.write_bytes(b"MZ")
    library = Library(tmp_path / "library.db")
    library.save("My title", exe, mangohud=True)
    game, = library.list()
    store = ManualMetadata(tmp_path / "manual.db")
    assert store.all() == {} and not store.path.exists()
    value = LocalMetadata(description="Local", genres="My genres")
    store.save(library, game, LocalMetadata(), value)
    assert ManualMetadata(store.path).all() == {game.prefix_key: value}
    assert library.list() == [game]
    with pytest.raises(ValueError, match="Local metadata changed"):
        store.save(library, game, LocalMetadata(), LocalMetadata())
    with pytest.raises(ValueError, match="Game changed"):
        store.save(library, replace(game, title="Wrong"), value, LocalMetadata())
    store.save(library, game, value, LocalMetadata())
    assert store.all() == {}
    assert library.list() == [game]


@pytest.mark.parametrize("kwargs", [
    {"description": "x" * 3001}, {"genres": "a\x00b"}, {"release_date": "x" * 101},
])
def test_local_fields_bounded(kwargs):
    with pytest.raises(ValueError):
        LocalMetadata(**kwargs)


def test_catalog_is_offline_and_locale_scoped(tmp_path):
    cache = MetadataCache(tmp_path / "cache.db")
    assert cache.catalog([42], "english") == {} and not cache.path.exists()
    data = remote()
    cache.refresh(42, fetch=lambda *_: data, now=1)
    assert cache.catalog([42, 43, 42], "english") == {42: data}
    assert cache.catalog([42], "russian") == {}
    assert cache.catalog([], "english") == {}



def test_failed_first_manual_save_can_be_reopened(tmp_path):
    library = Library(tmp_path / "library.db")
    exe = tmp_path / "game.exe"
    exe.write_bytes(b"MZ")
    library.save("Game", exe)
    game, = library.list()
    store = ManualMetadata(tmp_path / "manual.db")
    with pytest.raises(ValueError, match="Game changed"):
        store.save(library, replace(game, title="Wrong"), LocalMetadata(), LocalMetadata())
    assert store.all() == {}
    value = LocalMetadata(genres="Mine")
    store.save(library, game, LocalMetadata(), value)
    assert store.all() == {game.prefix_key: value}


def test_malformed_provider_row_does_not_hide_other_games(tmp_path):
    cache = MetadataCache(tmp_path / "cache.db")
    first = remote()
    second = replace(first, appid=43)
    cache.refresh(42, fetch=lambda *_: first, now=1)
    cache.refresh(43, fetch=lambda *_: second, now=1)
    with closing(sqlite3.connect(cache.path)) as conn, conn:
        conn.execute("UPDATE details SET payload=? WHERE appid=42", ("{broken",))
    assert cache.cached(42) is None
    assert cache.catalog([42, 43], "english") == {43: second}
    assert cache.refresh(42, fetch=lambda *_: first, now=2) == first
    assert cache.cached(42) == (first, 2)
