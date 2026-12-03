import json
import subprocess
import sys
from types import SimpleNamespace

import pytest

from gameunfold.library.runner_refs import runner_references
from gameunfold.runners.prefix import Prefix
from gameunfold.runners.releases import managed_lock, remove


def test_known_game_and_snapshot_references(tmp_path):
    root = tmp_path / "prefixes"
    runner = tmp_path / "runner"
    other = tmp_path / "other"
    game = SimpleNamespace(
        title="Game", runner=str(runner), prefix_root=None, prefix_key="a" * 32,
    )
    prefix = Prefix(root, game.prefix_key)
    prefix.prepare(tmp_path / "game.exe", runner, tmp_path / "legacy")
    assert runner_references(runner, [game], root) == [
        "Game (library)", "Game (live prefix)",
    ]
    prefix.prepare(tmp_path / "game.exe", other, tmp_path / "legacy")
    game.runner = str(other)
    assert runner_references(runner, [game], root) == ["Game (snapshot)"]
    assert runner_references(other, [game], root) == [
        "Game (library)", "Game (live prefix)",
    ]


def test_unavailable_custom_prefix_storage_blocks_removal(tmp_path):
    game = SimpleNamespace(
        title="Game", runner=None, prefix_root=str(tmp_path / "missing"),
        prefix_key="a" * 32,
    )
    with pytest.raises(ValueError, match="storage unavailable"):
        runner_references(tmp_path / "runner", [game], tmp_path / "prefixes")


def test_unregistered_prefix_and_receipt_protect_runner(tmp_path):
    root = tmp_path / "prefixes"
    runner = tmp_path / "runner"
    prefix = Prefix(root, "b" * 32)
    prefix.prepare(tmp_path / "game.exe", runner, tmp_path / "legacy")
    receipts = tmp_path / "receipts"
    job = receipts / ("c" * 32)
    job.mkdir(parents=True)
    (job / "receipt.json").write_text(json.dumps({"schema": 1, "runner": str(runner)}))
    refs = runner_references(runner, [], root, receipts)
    assert refs == [
        f"Unregistered prefix {prefix.directory.name} (live prefix)",
        f"Installation receipt {job.name}",
    ]


def test_managed_removal_blocked_by_other_process(tmp_path):
    root = tmp_path / "managed"
    runner = root / "GE-Proton-test"
    runner.mkdir(parents=True)
    marker = runner / "keep"
    marker.write_text("preserve")
    code = """
import sys
from pathlib import Path
from gameunfold.runners.releases import managed_lock
with managed_lock(Path(sys.argv[1])):
    print("LOCKED", flush=True)
    sys.stdin.readline()
"""
    with subprocess.Popen(
        [sys.executable, "-c", code, str(root)],
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
    ) as child:
        try:
            import select

            ready, _, _ = select.select([child.stdout], [], [], 10)
            assert ready and child.stdout.readline().strip() == "LOCKED"
            with pytest.raises(BlockingIOError):
                remove(runner, root, "", references=lambda _: [])
            assert marker.read_text() == "preserve"
        finally:
            child.communicate(input="\n", timeout=10)
    assert child.returncode == 0
    with managed_lock(root):
        assert marker.exists()
