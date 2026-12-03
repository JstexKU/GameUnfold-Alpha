import os

import pytest

from gameunfold.storage import save_restore
from gameunfold.storage.save_backups import SaveBackups

KEY = "a" * 32


@pytest.fixture
def setup(tmp_path):
    source = tmp_path / "saves"
    source.mkdir()
    (source / "slot").write_bytes(b"old")
    backups = SaveBackups(tmp_path / "backups")
    snapshot = backups.create(KEY, source)
    (source / "slot").write_bytes(b"current")
    (source / "new").write_bytes(b"new")
    return backups, source, snapshot


def test_restore_retains_original_and_safety_backup(setup):
    backups, source, snapshot = setup
    plan = save_restore.preview(backups, KEY, snapshot.name, (source,))
    result = save_restore.restore(backups, plan, (source,))
    assert (source / "slot").read_bytes() == b"old"
    assert not (source / "new").exists()
    assert (result.previous / "slot").read_bytes() == b"current"
    assert (result.previous / "new").read_bytes() == b"new"
    assert (result.safety_backup / "files/new").read_bytes() == b"new"
    assert backups.verify(KEY, result.safety_backup.name)["bytes"] == 10
    assert backups.verify(KEY, snapshot.name)["bytes"] == 3


def test_stale_preview_and_wrong_location_block(setup):
    backups, source, snapshot = setup
    plan = save_restore.preview(backups, KEY, snapshot.name, (source,))
    with pytest.raises(ValueError, match="not a configured"):
        save_restore.restore(backups, plan, ())
    (source / "slot").write_bytes(b"changed")
    with pytest.raises(ValueError, match="preview changed"):
        save_restore.restore(backups, plan, (source,))
    assert (source / "slot").read_bytes() == b"changed"


def test_corrupted_snapshot_rejected(setup):
    backups, source, snapshot = setup
    plan = save_restore.preview(backups, KEY, snapshot.name, (source,))
    (snapshot / "files/slot").write_bytes(b"bad")
    with pytest.raises(ValueError, match="integrity"):
        save_restore.restore(backups, plan, (source,))
    assert (source / "slot").read_bytes() == b"current"


def test_exchange_failure_preserves_original(setup, monkeypatch):
    backups, source, snapshot = setup
    plan = save_restore.preview(backups, KEY, snapshot.name, (source,))

    def fail(*_args):
        raise OSError("exchange unavailable")

    monkeypatch.setattr(save_restore, "exchange", fail)
    with pytest.raises(OSError, match="unavailable"):
        save_restore.restore(backups, plan, (source,))
    assert (source / "slot").read_bytes() == b"current"
    assert (source / "new").read_bytes() == b"new"
    assert len(backups.snapshots(KEY)) == 2


def test_interruption_after_exchange_never_deletes_original(setup, monkeypatch):
    backups, source, snapshot = setup
    plan = save_restore.preview(backups, KEY, snapshot.name, (source,))
    exchange = save_restore.exchange

    def interrupt(*args):
        exchange(*args)
        raise InterruptedError("after commit")

    monkeypatch.setattr(save_restore, "exchange", interrupt)
    with pytest.raises(InterruptedError):
        save_restore.restore(backups, plan, (source,))
    original, = source.parent.glob(".gameunfold-before-restore-*")
    assert (original / "slot").read_bytes() == b"current"
    assert (source / "slot").read_bytes() == b"old"


@pytest.mark.parametrize("kind", ["hardlink", "writable", "duplicate"])
def test_unsafe_manifest_blocks_restore(setup, kind):
    backups, source, snapshot = setup
    plan = save_restore.preview(backups, KEY, snapshot.name, (source,))
    marker = snapshot / "manifest.json"
    if kind == "hardlink":
        os.link(marker, snapshot / "alias")
    elif kind == "writable":
        marker.chmod(0o666)
    else:
        raw = marker.read_text()
        marker.write_text('{"version":1,' + raw[1:])
    with pytest.raises(ValueError, match="[Mm]anifest"):
        save_restore.restore(backups, plan, (source,))
    assert (source / "slot").read_bytes() == b"current"
    assert (source / "new").read_bytes() == b"new"
    assert len(backups.snapshots(KEY)) == 1


def test_backup_and_restore_files_private(setup):
    backups, source, snapshot = setup
    assert (snapshot / "manifest.json").stat().st_mode & 0o777 == 0o600
    assert (snapshot / "files/slot").stat().st_mode & 0o777 == 0o600
    plan = save_restore.preview(backups, KEY, snapshot.name, (source,))
    result = save_restore.restore(backups, plan, (source,))
    assert (source / "slot").stat().st_mode & 0o777 == 0o600
    assert (result.safety_backup / "files/slot").stat().st_mode & 0o777 == 0o600
