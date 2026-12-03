import json
import sqlite3
from contextlib import closing

import pytest

from gameunfold.storage.database import initialize
from gameunfold.storage.paths import Paths
from gameunfold.storage.profile_backup import MANIFEST, create, recover, verify


@pytest.fixture
def profile(tmp_path):
    paths = Paths(*(tmp_path / name for name in ("config", "data", "cache", "state")))
    paths.prepare()
    initialize(paths.data / "library.sqlite3")
    with closing(sqlite3.connect(paths.data / "library.environment.sqlite3")) as conn, conn:
        conn.execute("CREATE TABLE environment (game_key TEXT PRIMARY KEY, entries TEXT NOT NULL)")
        conn.execute("INSERT INTO environment VALUES (?, ?)", ("key", "private-fixture"))
    (paths.config / "settings.ini").write_text("[General]\nlanguage=ru\n")
    return paths


def test_private_roundtrip(profile, tmp_path):
    backup, staged = tmp_path / "backup", tmp_path / "staged"
    assert create(profile, backup) == 3
    assert len(verify(backup)["files"]) == 3
    assert recover(backup, staged, (profile.data, profile.config)) == 3
    assert (staged / "config/settings.ini").read_bytes() == (profile.config / "settings.ini").read_bytes()
    with closing(sqlite3.connect(staged / "data/library.environment.sqlite3")) as conn:
        assert conn.execute("SELECT entries FROM environment").fetchone() == ("private-fixture",)
    assert backup.stat().st_mode & 0o777 == 0o700
    assert (backup / "data/library.environment.sqlite3").stat().st_mode & 0o777 == 0o600
    assert not (backup / "cache").exists()
    assert not (backup / "state").exists()


def test_committed_wal_content(profile, tmp_path):
    path = profile.data / "library.environment.sqlite3"
    with closing(sqlite3.connect(path)) as conn:
        conn.execute("PRAGMA journal_mode=WAL")
        with conn:
            conn.execute("UPDATE environment SET entries='wal-fixture'")
        assert path.with_name(path.name + "-wal").exists()
        # This fixture proves SQLite snapshot behavior, not cross-database live consistency.
        backup = tmp_path / "backup"
        create(profile, backup)
        with closing(sqlite3.connect(backup / "data/library.environment.sqlite3")) as copied:
            assert copied.execute("SELECT entries FROM environment").fetchone() == ("wal-fixture",)
        assert not (backup / "data" / (path.name + "-wal")).exists()


@pytest.mark.parametrize("kind", ["changed", "extra", "missing", "link", "duplicate", "traversal"])
def test_recovery_refuses_tampering(profile, tmp_path, kind):
    backup, staged = tmp_path / "backup", tmp_path / "staged"
    create(profile, backup)
    path = backup / "config/settings.ini"
    if kind == "changed":
        path.write_text("[General]\nlanguage=en\n")
    elif kind == "extra":
        (backup / "data/extra").write_text("extra")
    elif kind == "missing":
        path.unlink()
    elif kind == "link":
        path.unlink()
        path.symlink_to(profile.config / "settings.ini")
    else:
        manifest = backup / MANIFEST
        data = json.loads(manifest.read_text())
        if kind == "duplicate":
            data["files"].append(data["files"][0])
        else:
            data["files"][0]["name"] = "../escape"
        manifest.write_text(json.dumps(data))
    with pytest.raises((OSError, ValueError)):
        recover(backup, staged)
    assert not staged.exists()
    assert (profile.config / "settings.ini").read_text() == "[General]\nlanguage=ru\n"


def test_destinations_and_unsupported_schema(profile, tmp_path):
    backup = tmp_path / "backup"
    create(profile, backup)
    with pytest.raises(ValueError):
        create(profile, backup)
    with pytest.raises(ValueError):
        recover(backup, profile.data / "nested", (profile.data, profile.config))
    with closing(sqlite3.connect(profile.data / "library.sqlite3")) as conn:
        conn.execute("PRAGMA user_version=999")
    with pytest.raises(ValueError):
        create(profile, tmp_path / "bad")
    assert not (tmp_path / "bad").exists()
