import json
import os
from pathlib import Path

import pytest

from gameunfold.storage.save_backups import SaveBackups

KEY = "a" * 32


def test_snapshot_and_verify_preserve_source(tmp_path):
    source = tmp_path / "saves"
    source.mkdir()
    (source / "empty").mkdir()
    (source / "slot").mkdir()
    original = source / "slot" / "save.dat"
    original.write_bytes(b"progress")
    backup = SaveBackups(tmp_path / "backups")
    path = backup.create(KEY, source)
    assert backup.snapshots(KEY) == (path,)
    result = backup.verify(KEY, path.name)
    assert result["bytes"] == 8
    assert (path / "files/slot/save.dat").read_bytes() == b"progress"
    assert (path / "files/empty").is_dir()
    assert original.read_bytes() == b"progress"
    original.write_bytes(b"new progress")
    assert backup.verify(KEY, path.name) == result


def test_corrupt_backup_and_manifest_rejected(tmp_path):
    source = tmp_path / "saves"
    source.mkdir()
    (source / "save").write_bytes(b"data")
    backup = SaveBackups(tmp_path / "backups")
    path = backup.create(KEY, source)
    (path / "files/save").write_bytes(b"wrong")
    with pytest.raises(ValueError, match="integrity"):
        backup.verify(KEY, path.name)
    manifest = path / "manifest.json"
    data = json.loads(manifest.read_text())
    data["game_key"] = "b" * 32
    manifest.write_text(json.dumps(data))
    with pytest.raises(ValueError, match="different game"):
        backup.verify(KEY, path.name)


@pytest.mark.parametrize("kind", ["file", "dir", "ancestor", "hardlink", "fifo"])
def test_reject_links_and_special_files(tmp_path, kind):
    source = tmp_path / "saves"
    source.mkdir()
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "secret").write_bytes(b"private")
    if kind == "file":
        (source / "link").symlink_to(outside / "secret")
    elif kind == "dir":
        (source / "link").symlink_to(outside)
    elif kind == "ancestor":
        (tmp_path / "alias").symlink_to(source)
        source = tmp_path / "alias"
    elif kind == "hardlink":
        (source / "link").hardlink_to(outside / "secret")
    else:
        os.mkfifo(source / "pipe")
    backup = SaveBackups(tmp_path / "backups")
    with pytest.raises((ValueError, OSError)):
        backup.create(KEY, source)
    assert backup.snapshots(KEY) == ()
    assert (outside / "secret").read_bytes() == b"private"


def test_cancel_and_overlap(tmp_path):
    source = tmp_path / "saves"
    source.mkdir()
    (source / "save").write_bytes(b"data")
    backup = SaveBackups(tmp_path / "backups")
    calls = 0

    def cancel():
        nonlocal calls
        calls += 1
        return calls > 5

    with pytest.raises(InterruptedError):
        backup.create(KEY, source, cancel)
    assert backup.snapshots(KEY) == ()
    assert not list(backup.directory(KEY).glob(".pending-*"))
    with pytest.raises(ValueError, match="overlap"):
        SaveBackups(source / "backup").create(KEY, source)
    with pytest.raises(ValueError):
        backup.verify(KEY, "../outside")
    with pytest.raises(ValueError):
        backup.create("../bad", source)
    assert (source / "save").read_bytes() == b"data"


def test_relative_and_root_sources_rejected(tmp_path):
    backup = SaveBackups(tmp_path / "backups")
    for path in (Path("relative"), Path("/")):
        with pytest.raises(ValueError):
            backup.create(KEY, path)
