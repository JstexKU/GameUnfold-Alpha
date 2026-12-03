import os

import pytest

from gameunfold.library.local import Library
from gameunfold.runners.prefix import Prefix, legacy_path

KEY = "a" * 32


def test_copy_legacy_and_preserve_links(tmp_path):
    exe = tmp_path / "game.exe"
    runner = tmp_path / "runner"
    legacy = tmp_path / "test"
    old = legacy_path(legacy, exe, runner)
    old.mkdir(parents=True)
    (old / "save.dat").write_text("saved")
    (old / "pfx").symlink_to(old, target_is_directory=True)
    external = tmp_path / "outside"
    external.write_text("external")
    (old / "external").symlink_to(external)
    manager = Prefix(tmp_path / "games", KEY)
    assert manager.prepare(exe, runner, legacy) == manager.path
    assert (manager.path / "save.dat").read_text() == "saved"
    assert (manager.path / "pfx").resolve() == manager.path
    assert (manager.path / "external").resolve() == external
    assert old.is_dir()
    assert os.readlink(old / "pfx") == str(old)
    assert manager.snapshots() == []


def test_same_prefix_and_backup_on_runner_change(tmp_path):
    manager = Prefix(tmp_path / "games", KEY)
    exe, first, second = (tmp_path / name for name in ("game.exe", "first", "second"))
    legacy = tmp_path / "test"
    path = manager.prepare(exe, first, legacy)
    (path / "save").write_text("before")
    assert manager.prepare(exe, first, legacy) == path
    assert manager.snapshots() == []
    assert manager.prepare(exe, second, legacy) == path
    backup, = manager.snapshots()
    assert (backup / "prefix/save").read_text() == "before"
    assert (backup / "runner.txt").read_text() == str(first)
    assert manager.last_runner() == str(second)
    assert (path / "save").read_text() == "before"


def test_restore_retains_current_and_snapshot(tmp_path):
    manager = Prefix(tmp_path / "games", KEY)
    path = manager.prepare(tmp_path / "game.exe", tmp_path / "runner", tmp_path / "test")
    (path / "save").write_text("original")
    backup = manager.backup()
    (path / "save").write_text("new")
    manager.restore(backup)
    assert (path / "save").read_text() == "original"
    assert backup.exists()
    assert {(p / "prefix/save").read_text() for p in manager.snapshots()} == {"original", "new"}


def test_ambiguous_legacy_requires_original_runner(tmp_path):
    exe = tmp_path / "game.exe"
    legacy = tmp_path / "test"
    runners = (tmp_path / "first", tmp_path / "second")
    for runner in runners:
        legacy_path(legacy, exe, runner).mkdir(parents=True)
    manager = Prefix(tmp_path / "games", KEY)
    with pytest.raises(ValueError, match="Multiple"):
        manager.prepare(exe, tmp_path / "third", legacy, runners)
    assert not manager.live.exists()
    manager.prepare(exe, runners[0], legacy, runners)
    assert manager.path.is_dir()


def test_failed_migration_keeps_original(tmp_path, monkeypatch):
    exe, runner, legacy = (tmp_path / name for name in ("game.exe", "runner", "test"))
    old = legacy_path(legacy, exe, runner)
    old.mkdir(parents=True)
    (old / "save").write_text("original")
    manager = Prefix(tmp_path / "games", KEY)

    def fail(_source, _target):
        raise OSError("disk full")

    monkeypatch.setattr("gameunfold.runners.prefix.copy_tree", fail)
    with pytest.raises(OSError, match="disk full"):
        manager.prepare(exe, runner, legacy)
    assert not manager.live.exists()
    assert (old / "save").read_text() == "original"


def test_symlink_root_and_invalid_backup(tmp_path):
    manager = Prefix(tmp_path / "games", KEY)
    manager.directory.parent.mkdir()
    outside = tmp_path / "outside"
    outside.mkdir()
    manager.directory.symlink_to(outside, target_is_directory=True)
    with pytest.raises(ValueError, match="Invalid managed"):
        manager.prepare(tmp_path / "game.exe", tmp_path / "runner", tmp_path / "test")
    with pytest.raises(ValueError, match="Invalid game"):
        Prefix(tmp_path, "../escape")
    manager.directory.unlink()
    manager.prepare(tmp_path / "game.exe", tmp_path / "runner", tmp_path / "test")
    with pytest.raises(ValueError, match="Invalid backup"):
        manager.restore(outside)


def test_size_does_not_follow_external_links(tmp_path):
    manager = Prefix(tmp_path / "games", KEY)
    path = manager.prepare(tmp_path / "game.exe", tmp_path / "runner", tmp_path / "test")
    external = tmp_path / "external"
    external.mkdir()
    (external / "large").write_bytes(b"x" * 100)
    (path / "external").symlink_to(external, target_is_directory=True)
    (path / "save").write_bytes(b"123")
    assert manager.size() == 3


def test_library_identity_survives_edit_and_not_reused(tmp_path):
    exe = tmp_path / "game.exe"
    exe.write_bytes(b"MZ")
    library = Library(tmp_path / "library.sqlite3")
    game_id = library.save("Game", exe)
    original, = library.list()
    root = tmp_path / "other-drive"
    root.mkdir()
    library.set_prefix_root(game_id, root)
    library.save("Renamed", exe, game_id=game_id)
    changed, = library.list()
    assert changed.prefix_key == original.prefix_key
    assert changed.prefix_root == str(root)
    library.remove(game_id)
    library.save("New", exe)
    new, = library.list()
    assert new.prefix_key != original.prefix_key


def test_usage_counts_sparse_files_and_hardlinks_once(tmp_path):
    manager = Prefix(tmp_path / "games", KEY)
    path = manager.prepare(tmp_path / "game.exe", tmp_path / "runner", tmp_path / "test")
    sparse = path / "sparse"
    with sparse.open("wb") as handle:
        handle.truncate(8 * 1024**2)
    os.link(sparse, path / "hardlink")
    (path / "loop").symlink_to(path, target_is_directory=True)
    usage = manager.usage()
    assert usage.active.logical == sparse.stat().st_size
    assert usage.active.allocated == (path.stat().st_blocks + sparse.stat().st_blocks) * 512
    assert usage.backup_count == 0
    assert usage.backups.allocated == 0


def test_usage_counts_backups_separately(tmp_path):
    manager = Prefix(tmp_path / "games", KEY)
    path = manager.prepare(tmp_path / "game.exe", tmp_path / "runner", tmp_path / "test")
    (path / "save").write_bytes(b"123")
    backup = manager.backup()
    (path / "save").write_bytes(b"12345")
    usage = manager.usage()
    assert usage.active.logical == 5
    assert usage.backup_count == 1
    assert usage.backups.logical == 3 + (backup / "runner.txt").stat().st_size
    assert usage.backups.allocated > 0


def test_usage_rejects_uninitialized_prefix(tmp_path):
    manager = Prefix(tmp_path / "games", KEY)
    with pytest.raises(ValueError, match="Directory unavailable"):
        manager.usage()

def test_backup_preflight_retains_live_prefix(tmp_path, monkeypatch):
    from collections import namedtuple

    manager = Prefix(tmp_path / "games", KEY)
    path = manager.prepare(tmp_path / "game.exe", tmp_path / "runner", tmp_path / "test")
    (path / "save").write_bytes(b"save data")
    usage = namedtuple("DiskUsage", "total used free")
    monkeypatch.setattr("gameunfold.runners.prefix.shutil.disk_usage",
                        lambda _path: usage(100, 100, 0))
    with pytest.raises(OSError, match="Insufficient free disk space"):
        manager.backup()
    assert (path / "save").read_bytes() == b"save data"
    assert not manager.snapshots()


def test_runner_marker_rejects_nonregular_and_oversized(tmp_path):
    manager = Prefix(tmp_path / "games", KEY)
    manager.prepare(tmp_path / "game.exe", tmp_path / "runner", tmp_path / "test")
    marker = manager.live / "runner.txt"
    marker.write_bytes(b"x" * 16385)
    with pytest.raises(ValueError, match="Oversized"):
        manager.last_runner()
    marker.unlink()
    os.mkfifo(marker)
    with pytest.raises(ValueError, match="Invalid"):
        manager.last_runner()


def test_interrupted_restore_recovers_original_on_prepare(tmp_path, monkeypatch):
    from pathlib import Path

    manager = Prefix(tmp_path / "games", KEY)
    exe = tmp_path / "game.exe"
    runner = tmp_path / "runner"
    legacy = tmp_path / "legacy"
    path = manager.prepare(exe, runner, legacy)
    (path / "save").write_text("snapshot")
    snapshot = manager.backup()
    (path / "save").write_text("original")
    rename = Path.rename

    def interrupt(self, target):
        if self.parent.name.startswith(".restore-") and target == manager.live:
            raise KeyboardInterrupt
        return rename(self, target)

    monkeypatch.setattr(Path, "rename", interrupt)
    with pytest.raises(KeyboardInterrupt):
        manager.restore(snapshot)
    assert not manager.live.exists()
    assert manager.pending_restore().is_dir()
    monkeypatch.setattr(Path, "rename", rename)
    assert manager.prepare(exe, runner, legacy) == path
    assert (path / "save").read_text() == "original"
    assert (snapshot / "prefix/save").read_text() == "snapshot"
    assert manager.pending_restore() is None


def test_restore_journal_rejects_invalid_reference(tmp_path):
    manager = Prefix(tmp_path / "games", KEY)
    manager.prepare(tmp_path / "game.exe", tmp_path / "runner", tmp_path / "legacy")
    manager.restore_journal.write_text("../outside")
    with pytest.raises(ValueError, match="Invalid restore journal"):
        manager.recover_restore()
    assert manager.path.is_dir()


def test_restore_journal_with_live_preserves_backup(tmp_path):
    manager = Prefix(tmp_path / "games", KEY)
    path = manager.prepare(tmp_path / "game.exe", tmp_path / "runner", tmp_path / "legacy")
    (path / "save").write_text("current")
    previous = manager.backups / ("before-restore-" + "a" * 32)
    previous.parent.mkdir()
    previous.mkdir()
    (previous / "prefix").mkdir()
    manager.begin_restore(previous)
    assert manager.recover_restore() is None
    assert previous.is_dir()
    assert (path / "save").read_text() == "current"
    assert manager.pending_restore() is None


def test_prefix_rejects_symlink_storage_root(tmp_path):
    real = tmp_path / "real"
    real.mkdir()
    alias = tmp_path / "alias"
    alias.symlink_to(real, target_is_directory=True)
    manager = Prefix(alias, KEY)
    with pytest.raises(ValueError, match="Invalid managed directory"):
        manager.prepare(tmp_path / "game.exe", tmp_path / "runner", tmp_path / "legacy")
    assert not list(real.iterdir())


def test_prefix_rejects_writable_live_directory(tmp_path):
    manager = Prefix(tmp_path / "games", KEY)
    path = manager.prepare(tmp_path / "game.exe", tmp_path / "runner", tmp_path / "legacy")
    (path / "save").write_text("original")
    manager.live.chmod(0o777)
    with pytest.raises(ValueError, match="Invalid managed directory"):
        manager.backup()
    assert (path / "save").read_text() == "original"


def test_prefix_state_markers_private(tmp_path):
    manager = Prefix(tmp_path / "games", KEY)
    manager.prepare(tmp_path / "game.exe", tmp_path / "runner", tmp_path / "legacy")
    assert (manager.live / "runner.txt").stat().st_mode & 0o777 == 0o600
    previous = manager.backups / ("before-restore-" + "b" * 32)
    manager.begin_restore(previous)
    assert manager.restore_journal.stat().st_mode & 0o777 == 0o600


@pytest.mark.parametrize("kind", ["hardlink", "writable"])
@pytest.mark.parametrize("journal", [False, True])
def test_prefix_rejects_unsafe_state_marker(tmp_path, kind, journal):
    manager = Prefix(tmp_path / "games", KEY)
    manager.prepare(tmp_path / "game.exe", tmp_path / "runner", tmp_path / "legacy")
    marker = manager.restore_journal if journal else manager.live / "runner.txt"
    marker.unlink(missing_ok=True)
    marker.write_text("before-restore-" + "b" * 32 if journal else "/runner")
    if kind == "hardlink":
        os.link(marker, tmp_path / "alias")
    else:
        marker.chmod(0o666)
    read = manager.pending_restore if journal else manager.last_runner
    with pytest.raises(ValueError, match="Invalid"):
        read()
    assert manager.path.is_dir()
