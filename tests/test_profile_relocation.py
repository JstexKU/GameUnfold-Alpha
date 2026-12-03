import json
import sqlite3
from contextlib import closing

import pytest

from gameunfold.library.local import Library
from gameunfold.storage import profile_backup, profile_relocation
from gameunfold.storage.paths import Paths


@pytest.fixture
def migration(tmp_path):
    paths = Paths(*(tmp_path / name for name in ("config", "data", "cache", "state")))
    paths.prepare()
    old, new = tmp_path / "old", tmp_path / "new"
    old.mkdir()
    new.mkdir()
    library = Library(paths.data / "library.sqlite3")
    for name in ("Game", "Missing"):
        exe = old / (name + ".exe")
        exe.write_bytes(b"MZ")
        library.save(name, exe)
    (new / "Game.exe").write_bytes(b"MZnew")
    (paths.config / "settings.ini").write_text("[General]\nlanguage=ru\n")
    source = tmp_path / "backup"
    profile_backup.create(paths, source)
    return source, old, new


def test_relocation_preserves_original_and_keys(migration, tmp_path):
    source, old, new = migration
    review = profile_relocation.inspect(source, old, new)
    assert {r.status for r in review.rows} == {"REMAP", "TARGET_MISSING"}
    destination = tmp_path / "relocated"
    assert profile_relocation.relocate(source, destination, review) == 1
    original = Library(source / profile_backup.REQUIRED).list()
    copied = Library(destination / profile_backup.REQUIRED).list()
    assert [g.prefix_key for g in copied] == [g.prefix_key for g in original]
    assert original[0].executable == str(old / "Game.exe")
    assert copied[0].executable == str(new / "Game.exe")
    assert copied[1].executable == original[1].executable
    assert (source / "config/settings.ini").read_bytes() == (
        destination / "config/settings.ini").read_bytes()
    profile_backup.verify(source)
    profile_backup.verify(destination)


def test_target_changed_after_review(migration, tmp_path):
    source, old, new = migration
    review = profile_relocation.inspect(source, old, new)
    (new / "Game.exe").unlink()
    with pytest.raises(ValueError):
        profile_relocation.relocate(source, tmp_path / "refused", review)
    assert not (tmp_path / "refused").exists()


def test_link_escape_and_invalid_exe(migration, tmp_path):
    source, old, new = migration
    (new / "Game.exe").unlink()
    (new / "Game.exe").symlink_to(old / "Game.exe")
    (new / "Missing.exe").write_bytes(b"not PE")
    review = profile_relocation.inspect(source, old, new)
    assert {r.status for r in review.rows} == {"OUTSIDE_ROOT", "TARGET_INVALID"}
    with pytest.raises(ValueError):
        profile_relocation.relocate(source, tmp_path / "refused", review)


def test_duplicate_target_refused(migration, tmp_path):
    source, old, new = migration
    (new / "Missing.exe").symlink_to(new / "Game.exe")
    review = profile_relocation.inspect(source, old, new)
    assert {r.status for r in review.rows} == {"CONFLICT"}
    with pytest.raises(ValueError):
        profile_relocation.relocate(source, tmp_path / "refused", review)


def test_original_machine_paths_unchanged(migration, tmp_path):
    source, old, new = migration
    with closing(sqlite3.connect(source / profile_backup.REQUIRED)) as conn, conn:
        conn.execute("UPDATE games SET runner=?,prefix_root=?,cover=?,last_log=?",
                     (str(old / "runner"), str(old), str(old / "cover"), str(old / "log")))
    # Recreate manifest for this trusted synthetic fixture.
    manifest = source / profile_backup.MANIFEST
    record = json.loads(manifest.read_text())
    for i, row in enumerate(record["files"]):
        if row["name"] == profile_backup.REQUIRED:
            record["files"][i] = profile_backup.entry(source / row["name"], row["name"])
    manifest.write_text(json.dumps(record))
    review = profile_relocation.inspect(source, old, new)
    destination = tmp_path / "relocated"
    assert profile_relocation.relocate(source, destination, review) == 1
    with closing(sqlite3.connect(destination / profile_backup.REQUIRED)) as conn:
        assert conn.execute("SELECT runner,prefix_root,cover,last_log FROM games LIMIT 1").fetchone() == (
            str(old / "runner"), str(old), str(old / "cover"), str(old / "log"),
        )
