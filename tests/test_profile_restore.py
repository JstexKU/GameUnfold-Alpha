import pytest
from PySide6.QtCore import QSettings

from gameunfold.library.local import Library
from gameunfold.storage import profile_backup as backup
from gameunfold.storage import profile_restore as restore
from gameunfold.storage.paths import Paths


@pytest.fixture
def profiles(tmp_path):
    paths = Paths(*(tmp_path / name for name in ("config", "data", "cache", "state")))
    paths.prepare()
    exe = tmp_path / "Game.exe"
    exe.write_bytes(b"MZ")
    library = Library(paths.data / "library.sqlite3")
    library.save("Original", exe)
    settings = QSettings(str(paths.config / "settings.ini"), QSettings.Format.IniFormat)
    settings.setValue("language", "en")
    settings.sync()
    del settings
    source_paths = Paths(*(tmp_path / ("source-" + name)
                           for name in ("config", "data", "cache", "state")))
    source_paths.prepare()
    Library(source_paths.data / "library.sqlite3").save("Restored", exe)
    settings = QSettings(str(source_paths.config / "settings.ini"), QSettings.Format.IniFormat)
    settings.setValue("language", "ru")
    settings.setValue("launch/trusted/test", "old-trust")
    settings.sync()
    del settings
    source = tmp_path / "source"
    backup.create(source_paths, source)
    return paths, source


def title(paths):
    return Library(paths.data / "library.sqlite3").list()[0].title


def test_restore_and_safety_copy(profiles, tmp_path):
    paths, source = profiles
    unrelated = paths.data / "unrelated"
    unrelated.write_text("keep")
    safety = tmp_path / "safety"
    with restore.profile_lock(paths):
        assert restore.restore_locked(paths, source, safety, restore.manifest_pin(source)) == 2
    assert title(paths) == "Restored"
    assert Library(safety / backup.REQUIRED).list()[0].title == "Original"
    assert unrelated.read_text() == "keep"
    settings = QSettings(str(paths.config / "settings.ini"), QSettings.Format.IniFormat)
    assert settings.value("language") == "ru"
    assert not settings.contains("launch/trusted/test")
    backup.verify(safety)
    backup.verify(source)
    assert not (paths.data / restore.PENDING).exists()


def test_refuse_concurrent_writer_and_changed_pin(profiles, tmp_path):
    paths, source = profiles
    with restore.profile_lock(paths):
        with pytest.raises(BlockingIOError), restore.profile_lock(paths):
            pass
        with pytest.raises(ValueError):
            restore.restore_locked(paths, source, tmp_path / "safety", "0" * 64)
    assert title(paths) == "Original"
    assert not (tmp_path / "safety").exists()


def test_ordinary_failure_rolls_back(profiles, tmp_path, monkeypatch):
    paths, source = profiles
    original = restore.replace_one
    calls = []

    def fail_once(paths, source, name, expected):
        calls.append(name)
        if len(calls) == 3:
            raise OSError("fixture failure")
        original(paths, source, name, expected)

    monkeypatch.setattr(restore, "replace_one", fail_once)
    with restore.profile_lock(paths), pytest.raises(OSError):
        restore.restore_locked(paths, source, tmp_path / "safety", restore.manifest_pin(source))
    assert title(paths) == "Original"
    assert not (paths.data / restore.PENDING).exists()
    backup.verify(tmp_path / "safety")


def test_interrupted_restore_requires_explicit_rollback(profiles, tmp_path, monkeypatch):
    paths, source = profiles
    original = restore.replace_one

    def interrupt(paths, source, name, expected):
        original(paths, source, name, expected)
        if name == "config/settings.ini":
            raise KeyboardInterrupt

    monkeypatch.setattr(restore, "replace_one", interrupt)
    with restore.profile_lock(paths), pytest.raises(KeyboardInterrupt):
        restore.restore_locked(paths, source, tmp_path / "safety", restore.manifest_pin(source))
    assert (paths.data / restore.PENDING).is_dir()
    with pytest.raises(ValueError), restore.profile_lock(paths):
        pass
    monkeypatch.setattr(restore, "replace_one", original)
    with restore.profile_lock(paths, allow_pending=True):
        restore.rollback_locked(paths)
    assert title(paths) == "Original"
    assert not (paths.data / restore.PENDING).exists()


def test_refuses_sidecar_before_backup(profiles, tmp_path):
    paths, source = profiles
    sidecar = paths.data / "library.sqlite3-wal"
    sidecar.write_bytes(b"fixture")
    with restore.profile_lock(paths), pytest.raises(ValueError):
        restore.restore_locked(paths, source, tmp_path / "safety", restore.manifest_pin(source))
    assert sidecar.read_bytes() == b"fixture"
    assert not (tmp_path / "safety").exists()
