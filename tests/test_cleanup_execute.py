import fcntl
import os

import pytest

from gameunfold.storage.cleanup_execute import remove_orphan_cache
from gameunfold.storage.cleanup_review import review
from gameunfold.storage.paths import Paths


@pytest.fixture
def orphan(tmp_path):
    paths = Paths(*(tmp_path / name for name in ("config", "data", "cache", "state")))
    root = paths.state / "downloads"
    cache = root / "cache"
    cache.mkdir(parents=True)
    path = cache / ("a" * 32 + ".resume")
    path.write_bytes(b"data")
    os.utime(path, (1, 1))
    item = review(paths, paths.data / "runners/proton", (), (), (), root, "",
                  now=10 * 86400).rows[0]
    return root, path, item


def test_explicit_orphan_cleanup(orphan):
    root, path, item = orphan
    with pytest.raises(ValueError):
        remove_orphan_cache(root, item)
    assert path.exists()
    assert remove_orphan_cache(root, item, confirmed=True, now=10 * 86400) == 4
    assert not path.exists()


def test_changed_candidate_is_preserved(orphan):
    root, path, item = orphan
    path.write_bytes(b"changed")
    with pytest.raises(ValueError):
        remove_orphan_cache(root, item, confirmed=True)
    assert path.read_bytes() == b"changed"


def test_engine_lock_blocks_cleanup(orphan):
    root, path, item = orphan
    with (root / ".lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        with pytest.raises(BlockingIOError):
            remove_orphan_cache(root, item, confirmed=True)
    assert path.exists()


def test_symlink_replacement_is_preserved(orphan, tmp_path):
    root, path, item = orphan
    outside = tmp_path / "save"
    outside.write_bytes(b"save")
    path.unlink()
    path.symlink_to(outside)
    with pytest.raises(ValueError):
        remove_orphan_cache(root, item, confirmed=True)
    assert outside.read_bytes() == b"save"
    assert path.is_symlink()


def test_unreadable_record_blocks_cleanup(orphan):
    root, path, item = orphan
    (root / ("a" * 32 + ".json")).write_text("invalid")
    with pytest.raises(ValueError):
        remove_orphan_cache(root, item, confirmed=True)
    assert path.exists()


def test_fifo_record_blocks_cleanup(orphan):
    root, path, item = orphan
    os.mkfifo(root / ("b" * 32 + ".json"))
    with pytest.raises(ValueError, match="references"):
        remove_orphan_cache(root, item, confirmed=True, now=10 * 86400)
    assert path.exists()


@pytest.mark.parametrize("folder", ["root", "cache"])
def test_writable_storage_blocks_cleanup(orphan, folder):
    root, path, item = orphan
    target = root if folder == "root" else path.parent
    target.chmod(0o777)
    with pytest.raises(ValueError, match="Unsafe download"):
        remove_orphan_cache(root, item, confirmed=True, now=10 * 86400)
    assert path.exists()


def test_unsafe_lock_blocks_cleanup(orphan):
    root, path, item = orphan
    lock = root / ".lock"
    lock.touch()
    lock.chmod(0o666)
    with pytest.raises(ValueError, match="Unsafe download lock"):
        remove_orphan_cache(root, item, confirmed=True, now=10 * 86400)
    assert path.exists()
