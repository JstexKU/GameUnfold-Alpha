import json

import pytest

from gameunfold.library.local import Library
from gameunfold.storage.save_backups import SaveBackups
from gameunfold.storage.save_locations import SaveLocations
from gameunfold.storage.save_restore import preview, restore
from gameunfold.storage.save_retention import archive, review

KEY = "a" * 32


def test_archive_only_excess_automatic_and_restore_access(tmp_path):
    source = tmp_path / "saves"
    source.mkdir()
    backups = SaveBackups(tmp_path / "backups")
    manual = backups.create(KEY, source)
    safety = backups.create(KEY, source, kind="safety")
    legacy = backups.create(KEY, source)
    manifest = legacy / "manifest.json"
    data = json.loads(manifest.read_text())
    del data["kind"]
    manifest.write_text(json.dumps(data))
    first = backups.create(KEY, source, kind="automatic")
    latest = backups.create(KEY, source, kind="automatic")
    plan = review(backups, KEY, 1)
    assert [row[0] for row in plan.rows] == [first.name]
    assert archive(backups, plan, 1) == 1
    archived = "archived-" + first.name
    assert backups.verify(KEY, archived)["kind"] == "automatic"
    assert not first.exists()
    assert all(path.is_dir() for path in (manual, safety, legacy, latest))
    assert len(backups.snapshots(KEY)) == 5
    assert not review(backups, KEY, 1).rows
    assert not review(backups, KEY, 0).rows


def test_stale_archive_plan_rejected(tmp_path):
    source = tmp_path / "saves"
    source.mkdir()
    backups = SaveBackups(tmp_path / "backups")
    first = backups.create(KEY, source, kind="automatic")
    backups.create(KEY, source, kind="automatic")
    plan = review(backups, KEY, 1)
    with pytest.raises(ValueError, match="plan changed"):
        archive(backups, plan, 2)
    assert first.is_dir()


def test_retention_target_persists_without_file_changes(tmp_path):
    library = Library(tmp_path / "library.db")
    exe = tmp_path / "game.exe"
    exe.write_bytes(b"MZ")
    library.save("Game", exe)
    game, = library.list()
    store = SaveLocations(tmp_path / "locations.db", tmp_path / "backups")
    assert store.retention(game.prefix_key) == 0
    store.set_retention(library, game, 0, 5)
    assert store.retention(game.prefix_key) == 5
    with pytest.raises(ValueError, match="changed"):
        store.set_retention(library, game, 0, 2)
    assert not store.backup_root.exists()
    assert library.list() == [game]



def test_corrupt_newest_does_not_count_as_retained_copy(tmp_path):
    source = tmp_path / "saves"
    source.mkdir()
    (source / "slot").write_bytes(b"save")
    backups = SaveBackups(tmp_path / "backups")
    first = backups.create(KEY, source, kind="automatic")
    newest = backups.create(KEY, source, kind="automatic")
    (newest / "files/slot").write_bytes(b"bad")
    assert review(backups, KEY, 1).rows == ()
    assert first.is_dir() and newest.is_dir()


def test_archived_snapshot_restores_and_retains_safety_copy(tmp_path):
    source = tmp_path / "saves"
    source.mkdir()
    (source / "slot").write_bytes(b"original")
    backups = SaveBackups(tmp_path / "backups")
    first = backups.create(KEY, source, kind="automatic")
    (source / "slot").write_bytes(b"current")
    backups.create(KEY, source, kind="automatic")
    assert archive(backups, review(backups, KEY, 1), 1) == 1
    name = "archived-" + first.name
    plan = preview(backups, KEY, name, (source,))
    result = restore(backups, plan, (source,))
    assert (source / "slot").read_bytes() == b"original"
    assert (result.previous / "slot").read_bytes() == b"current"
    assert backups.verify(KEY, result.safety_backup.name)["kind"] == "safety"
    assert backups.verify(KEY, name)["kind"] == "automatic"


def test_cancel_archive_leaves_all_copies(tmp_path):
    source = tmp_path / "saves"
    source.mkdir()
    backups = SaveBackups(tmp_path / "backups")
    first = backups.create(KEY, source, kind="automatic")
    second = backups.create(KEY, source, kind="automatic")
    plan = review(backups, KEY, 1)
    with pytest.raises(InterruptedError):
        archive(backups, plan, 1, lambda: True)
    assert first.is_dir() and second.is_dir()
