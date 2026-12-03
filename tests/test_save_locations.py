import pytest

from gameunfold.library.local import Library
from gameunfold.storage.save_locations import SaveLocations, discover


def test_discovery_is_bounded_and_does_not_follow_links(tmp_path):
    prefix = tmp_path / "prefix"
    user = prefix / "drive_c/users/steamuser"
    save = user / "AppData/Local/Game/Saved/SaveGames"
    save.mkdir(parents=True)
    another = user / "Documents/Game/saves"
    another.mkdir(parents=True)
    outside = tmp_path / "outside"
    (outside / "saves").mkdir(parents=True)
    (user / "AppData/Local/link").symlink_to(outside)
    (user / "Saved Games").symlink_to(outside)
    (user / "Documents/Game/unrelated").mkdir()
    found = discover(prefix)
    assert set(found.paths) == {save, another}
    assert not discover(tmp_path / "missing").paths
    with pytest.raises(InterruptedError):
        discover(prefix, lambda: True)


def test_locations_are_explicit_and_game_scoped(tmp_path):
    exe = tmp_path / "game.exe"
    exe.write_bytes(b"MZ")
    library = Library(tmp_path / "library.db")
    library.save("Game", exe)
    game, = library.list()
    source = tmp_path / "save"
    source.mkdir()
    (source / "data").write_bytes(b"save")
    store = SaveLocations(tmp_path / "locations.db", tmp_path / "backups")
    assert store.get(game.prefix_key) == ()
    assert not store.path.exists()
    assert store.save(library, game, (), (source,)) == (source,)
    assert store.get(game.prefix_key) == (source,)
    assert store.get("other") == ()
    with pytest.raises(ValueError, match="changed"):
        store.save(library, game, (), ())
    child = source / "child"
    child.mkdir()
    with pytest.raises(ValueError, match="overlap"):
        store.save(library, game, (source,), (source, child))
    assert store.save(library, game, (source,), ()) == ()
    assert (source / "data").read_bytes() == b"save"
    assert library.list() == [game]


def test_link_and_backup_root_rejected(tmp_path):
    exe = tmp_path / "game.exe"
    exe.write_bytes(b"MZ")
    library = Library(tmp_path / "library.db")
    library.save("Game", exe)
    game, = library.list()
    source = tmp_path / "save"
    source.mkdir()
    link = tmp_path / "link"
    link.symlink_to(source)
    backup = tmp_path / "backups"
    backup.mkdir()
    store = SaveLocations(tmp_path / "locations.db", backup)
    with pytest.raises((OSError, ValueError)):
        store.save(library, game, (), (link,))
    with pytest.raises(ValueError, match="overlap"):
        store.save(library, game, (), (backup,))
    assert store.get(game.prefix_key) == ()
