import os
from types import SimpleNamespace

import pytest

from gameunfold.downloads.store import Download
from gameunfold.runners.proton import Proton
from gameunfold.storage.inventory import Target, application_targets, inventory, library_targets
from gameunfold.storage.paths import Paths


def test_sparse_files_hardlinks_overlap_and_no_follow(tmp_path):
    first = tmp_path / "first"
    first.mkdir()
    child = first / "child"
    child.mkdir()
    data = child / "save"
    with data.open("wb") as handle:
        handle.truncate(1024**2)
    (first / "alias").hardlink_to(data)
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "secret").write_bytes(b"not counted")
    (first / "link").symlink_to(outside)
    os.mkfifo(first / "pipe")
    result = inventory((
        Target("game", "first", first),
        Target("game", "child", child),
        Target("game", "outside", outside),
    ))
    assert result.rows[0].files == 1
    assert result.rows[0].logical == 1024**2
    assert result.rows[0].allocated == data.stat().st_blocks * 512
    assert result.rows[0].shared == 1
    assert result.rows[0].skipped == 2
    assert result.rows[1].shared == 1 and result.rows[1].logical == 0
    assert result.logical == 1024**2 + len(b"not counted")
    assert len(result.filesystems) == 1
    assert result.filesystems[0].total > 0


def test_missing_and_symlink_ancestor_reported(tmp_path):
    real = tmp_path / "real"
    (real / "nested").mkdir(parents=True)
    (real / "nested/data").write_bytes(b"private")
    alias = tmp_path / "alias"
    alias.symlink_to(real)
    report = inventory((
        Target("x", "missing", tmp_path / "missing"),
        Target("x", "alias", alias / "nested"),
    ))
    assert [row.status for row in report.rows] == ["missing", "unavailable"]
    assert report.logical == 0
    assert not (tmp_path / "missing").exists()


def test_scan_limits_and_cancellation(tmp_path):
    for index in range(5):
        (tmp_path / str(index)).write_bytes(b"data")
    target = Target("x", "root", tmp_path)
    result = inventory((target,), limit=2)
    assert result.limited
    assert result.rows[0].status == "partial"
    assert result.logical == 8
    with pytest.raises(InterruptedError):
        inventory((target,), lambda: True)


def test_registered_prefix_precedes_game_estimate(tmp_path):
    paths = Paths(*(tmp_path / part for part in ("config", "data", "cache", "state")))
    key = "a" * 32
    root = tmp_path / "external"
    game_dir = root / key / "live/prefix/drive_c/Game"
    game_dir.mkdir(parents=True)
    exe = game_dir / "game.exe"
    exe.write_bytes(b"MZ")
    game = SimpleNamespace(prefix_root=str(root), prefix_key=key, title="Game", executable=str(exe))
    targets = library_targets(paths, (game,))
    assert [item.category for item in targets] == [
        "prefix", "prefix_backups", "save_backups", "game_estimate",
    ]
    assert targets[-1].estimated
    result = inventory(targets)
    assert result.logical == 2
    assert result.rows[-1].shared == 1
    assert not paths.data.exists()



def test_application_inventory_counts_known_locations_once(tmp_path):
    paths = Paths(*(tmp_path / part for part in ("config", "data", "cache", "state")))
    runner = paths.data / "runners/proton/GE"
    runner.mkdir(parents=True)
    (runner / "proton").write_bytes(b"runner")
    folder = tmp_path / ("download-" + "a" * 32)
    folder.mkdir()
    (folder / "data").write_bytes(b"payload")
    cache = paths.state / "downloads/cache"
    cache.mkdir(parents=True)
    (cache / "resume").write_bytes(b"resume")
    download = Download("a" * 32, "private-source", "magnet", str(folder), "Game")
    targets = application_targets(paths, (), (Proton("GE", runner, "managed"),), (download,))
    result = inventory(targets)
    assert result.logical == len(b"runnerpayloadresume")
    assert any(row.target.category == "download" and row.logical == 7 for row in result.rows)
    assert any(row.target.category == "runner_storage" and row.logical == 0 for row in result.rows)
    assert "private-source" not in repr(result)
