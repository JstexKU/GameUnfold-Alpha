import pytest

from gameunfold.library.local import Library
from gameunfold.storage.save_automatic import backup_changed
from gameunfold.storage.save_backups import SaveBackups
from gameunfold.storage.save_locations import AutoPolicy, SaveLocations


def test_policy_defaults_and_explicit_opt_in(tmp_path):
    library = Library(tmp_path / "library.db")
    exe = tmp_path / "game.exe"
    exe.write_bytes(b"MZ")
    library.save("Game", exe)
    game, = library.list()
    store = SaveLocations(tmp_path / "locations.db", tmp_path / "backups")
    assert store.policy(game.prefix_key) == AutoPolicy()
    with pytest.raises(ValueError, match="Configure"):
        store.set_policy(library, game, AutoPolicy(), AutoPolicy(True, True))
    source = tmp_path / "saves"
    source.mkdir()
    store.save(library, game, (), (source,))
    store.set_policy(library, game, AutoPolicy(), AutoPolicy(True, True))
    assert store.policy(game.prefix_key) == AutoPolicy(True, True)
    with pytest.raises(ValueError, match="changed"):
        store.set_policy(library, game, AutoPolicy(), AutoPolicy(True, False))
    store.set_policy(library, game, AutoPolicy(True, True), AutoPolicy())
    assert store.policy(game.prefix_key) == AutoPolicy()
    assert library.list() == [game]


def test_multiple_locations_and_verified_deduplication(tmp_path):
    backups = SaveBackups(tmp_path / "backups")
    key = "a" * 32
    first, second = tmp_path / "first", tmp_path / "second"
    for path in (first, second):
        path.mkdir()
        (path / "save").write_bytes(b"one")
    paths = (first, second)
    result = backup_changed(backups, key, paths, lambda: False)
    assert (result.created, result.unchanged) == (2, 0)
    result = backup_changed(backups, key, paths, lambda: False)
    assert (result.created, result.unchanged) == (0, 2)
    (first / "save").write_bytes(b"two")
    result = backup_changed(backups, key, paths, lambda: False)
    assert (result.created, result.unchanged) == (1, 1)
    latest = next(row for row in backups.history(key).rows if row.source == str(first))
    (backups.directory(key) / latest.name / "files/save").write_bytes(b"bad")
    result = backup_changed(backups, key, paths, lambda: False)
    assert (result.created, result.unchanged) == (1, 1)
    assert len(backups.snapshots(key)) == 4
    with pytest.raises(InterruptedError):
        backup_changed(backups, key, paths, lambda: True)
    assert (first / "save").read_bytes() == b"two"
