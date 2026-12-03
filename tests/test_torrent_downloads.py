import base64
import os
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

from gameunfold.downloads import cache, engine, store
from gameunfold.downloads.engine import Engine
from gameunfold.downloads.store import (
    Store,
    magnet_source,
    torrent_source,
    validate_folder,
    validate_paths,
)

MAGNET = "magnet:?xt=urn:btih:" + "a" * 40


@pytest.mark.parametrize("value", [
    MAGNET,
    "magnet:?xt=urn:btih:" + "A" * 32,
    "magnet:?xt=urn:btmh:1220" + "1" * 64,
])
def test_magnet_valid(value):
    assert magnet_source(value) == value


@pytest.mark.parametrize("value", [
    "https://example.org/file",
    "magnet:?dn=test",
    "magnet:?xt=urn:btih:invalid",
    MAGNET + "\n&dn=bad",
])
def test_magnet_invalid(value):
    with pytest.raises(ValueError):
        magnet_source(value)


def test_store_preserves_files_and_record(tmp_path):
    store = Store(tmp_path / "state")
    record = store.create(MAGNET, "magnet", tmp_path, "Demo")
    folder = validate_folder(record)
    assert folder.parent == tmp_path
    payload = folder / "payload"
    payload.write_text("example")
    assert Store(store.root).load() == ([record], [])
    assert store.path(record.key).stat().st_mode & 0o777 == 0o600
    store.remove(record.key)
    assert payload.read_text() == "example"
    assert store.load() == ([], [])


def test_store_load_corrupt_record(tmp_path):
    store = Store(tmp_path / "state")
    record = store.create(MAGNET, "magnet", tmp_path, "Demo")
    (store.root / "invalid.json").write_text("{}")
    records, errors = store.load()
    assert records == [record]
    assert len(errors) == 1


def test_torrent_source_is_bounded(tmp_path, monkeypatch):
    path = tmp_path / "sample.torrent"
    path.write_bytes(b"abc")
    assert base64.b64decode(torrent_source(path)) == b"abc"
    monkeypatch.setattr(store, "MAX_TORRENT", 2)
    with pytest.raises(ValueError):
        torrent_source(path)
    fifo = tmp_path / "fifo"
    os.mkfifo(fifo)
    with pytest.raises(ValueError):
        torrent_source(fifo)


class Files:
    def __init__(self, path, flags=0):
        self.path = path
        self.flags = flags

    def num_files(self):
        return 1

    def file_path(self, _index):
        return self.path

    def file_flags(self, _index):
        return self.flags


@pytest.mark.parametrize("path", ["../escape", "/absolute", "dir/../file", "dir\\file"])
def test_unsafe_payload_paths(tmp_path, path):
    with pytest.raises(ValueError):
        validate_paths(tmp_path, Files(path), 8)


def test_symlink_and_hardlink_payload(tmp_path):
    target = tmp_path / "target"
    target.write_text("data")
    (tmp_path / "link").symlink_to(target)
    os.link(target, tmp_path / "hard")
    for files in (Files("link"), Files("hard"), Files("new", 8)):
        with pytest.raises(ValueError):
            validate_paths(tmp_path, files, 8)
    validate_paths(tmp_path, Files("new/regular"), 8)


def test_download_root_replaced_by_symlink(tmp_path):
    store = Store(tmp_path / "state")
    record = store.create(MAGNET, "magnet", tmp_path, "Demo")
    folder = Path(record.folder)
    folder.rmdir()
    folder.symlink_to(tmp_path, target_is_directory=True)
    with pytest.raises(ValueError):
        validate_folder(record)


def make_torrent(lt, source, parent):
    if hasattr(lt, "list_files"):
        entries = lt.list_files(str(source))
        torrent = lt.create_torrent(entries, 16384)
    else:
        files = lt.file_storage()
        lt.add_files(files, str(source))
        torrent = lt.create_torrent(files, 16384)
    lt.set_piece_hashes(torrent, str(parent))
    # libtorrent 2.0 may borrow the file_storage until generate() returns.
    return lt.bencode(torrent.generate())


def test_native_existing_payload_recheck(tmp_path):
    """Native smoke test: no trackers, DHT or remote peers, no copyrighted payload."""
    lt = pytest.importorskip("libtorrent")
    source = tmp_path / "example.txt"
    source.write_bytes(b"GameUnfold test payload" * 1000)
    data = make_torrent(lt, source, tmp_path)
    metainfo = tmp_path / "example.torrent"
    metainfo.write_bytes(data)
    settings = {
        "enable_dht": False, "enable_lsd": False, "listen_interfaces": "127.0.0.1:0",
    }
    state = tmp_path / "state"
    engine = Engine(state, lt, settings)
    try:
        key = engine.add(str(metainfo), "torrent", tmp_path)
        assert engine.session is None
        with pytest.raises(ValueError, match="already"):
            engine.add(str(metainfo), "torrent", tmp_path)
        folder = Path(engine.tasks[key].record.folder)
        (folder / source.name).write_bytes(source.read_bytes())
        engine.resume(key)
        deadline = time.monotonic() + 15
        while time.monotonic() < deadline:
            engine.poll()
            row = engine.rows()[0]
            if row["state"] == "complete":
                break
            if row["state"] == "error":
                pytest.fail(row["error"])
            time.sleep(0.1)
        assert engine.rows()[0]["state"] == "complete"
        assert engine.tasks[key].paused
    finally:
        engine.close()
    engine = Engine(state, lt, settings)
    try:
        assert engine.rows()[0]["state"] == "paused"
        assert engine.session is None
        engine.remove(key)
        assert (folder / source.name).read_bytes() == source.read_bytes()
    finally:
        engine.close()


def test_native_magnet_loopback_transfer(tmp_path):
    lt = pytest.importorskip("libtorrent")
    source = tmp_path / "sample.txt"
    source.write_bytes(b"GameUnfold local network fixture" * 4096)
    data = make_torrent(lt, source, tmp_path)
    info = (lt.load_torrent_buffer(data).ti
            if hasattr(lt, "load_torrent_buffer") else lt.torrent_info(lt.bdecode(data)))
    settings = {
        "enable_dht": False, "enable_lsd": False, "listen_interfaces": "127.0.0.1:0",
        "enable_upnp": False, "enable_natpmp": False,
    }
    seed = lt.session(settings)
    params = lt.add_torrent_params()
    params.ti = info
    params.save_path = str(tmp_path)
    params.flags |= lt.torrent_flags.seed_mode
    params.flags &= ~(lt.torrent_flags.paused | lt.torrent_flags.auto_managed)
    seed_handle = seed.add_torrent(params)
    engine = Engine(tmp_path / "state", lt, settings)
    try:
        magnet = "magnet:?xt=urn:btih:" + str(info.info_hashes().v1)
        key = engine.add(magnet, "magnet", tmp_path)
        engine.resume(key)
        task = engine.tasks[key]
        deadline = time.monotonic() + 30
        next_peer = 0
        while time.monotonic() < deadline:
            if time.monotonic() >= next_peer and seed.listen_port():
                task.handle.connect_peer(("127.0.0.1", seed.listen_port()))
                next_peer = time.monotonic() + 2
            engine.poll()
            row = engine.rows()[0]
            if row["state"] == "error":
                pytest.fail(row["error"])
            if row["state"] == "complete":
                break
            time.sleep(0.1)
        assert engine.rows()[0]["state"] == "complete"
        assert task.approved and task.paused
        assert (Path(task.record.folder) / source.name).read_bytes() == source.read_bytes()
    finally:
        engine.close()
        seed.remove_torrent(seed_handle)

    # Actual native resume alert must persist magnet metadata, not just a synthetic blob.
    restored = Engine(tmp_path / "state", lt, settings)
    try:
        assert restored.session is None
        assert restored.tasks[key].paused
        cached = restored.cached_params(restored.tasks[key])
        assert cached is not None and cached.ti is not None
        assert restored.file_rows(key)[0][1] == source.name
        assert restored.rows()[0]["progress"] == 100
        restored.recheck(key)
        deadline = time.monotonic() + 15
        while time.monotonic() < deadline:
            restored.poll()
            row = restored.rows()[0]
            if row["state"] == "error":
                pytest.fail(row["error"])
            if row["state"] == "complete":
                break
            time.sleep(0.1)
        assert restored.rows()[0]["state"] == "complete"
        assert restored.tasks[key].paused
        payload = Path(restored.tasks[key].record.folder) / source.name
        assert payload.read_bytes() == source.read_bytes()
    finally:
        restored.close()


@pytest.mark.parametrize("attributes", [
    {"__version__": "2.1.2"},
    {"version": "2.0.11"},
    {"__version__": "2.1.2.0", "version": "2.1.2"},
])
def test_binding_supports_modern_and_legacy_version(monkeypatch, attributes):
    module = SimpleNamespace(**attributes)
    monkeypatch.setattr(engine.importlib, "import_module", lambda _name: module)
    assert engine.binding() is module


@pytest.mark.parametrize("attributes", [{"__version__": "1.2.19"}, {}])
def test_binding_rejects_unsupported_version(monkeypatch, attributes):
    module = SimpleNamespace(**attributes)
    monkeypatch.setattr(engine.importlib, "import_module", lambda _name: module)
    with pytest.raises(RuntimeError, match="2.x"):
        engine.binding()


@pytest.mark.parametrize("complete", [True, False])
def test_native_recheck_restored_without_starting_download(tmp_path, complete):
    lt = pytest.importorskip("libtorrent")
    source = tmp_path / "fixture.txt"
    source.write_bytes(b"local verification" * 4096)
    data = make_torrent(lt, source, tmp_path)
    metainfo = tmp_path / "fixture.torrent"
    metainfo.write_bytes(data)
    settings = {
        "enable_dht": False, "enable_lsd": False, "listen_interfaces": "127.0.0.1:0",
    }
    state = tmp_path / "state"
    manager = Engine(state, lt, settings)
    try:
        key = manager.add(str(metainfo), "torrent", tmp_path)
        folder = Path(manager.tasks[key].record.folder)
        data = source.read_bytes() if complete else source.read_bytes()[:16384]
        (folder / source.name).write_bytes(data)
    finally:
        manager.close()
    manager = Engine(state, lt, settings)
    try:
        assert manager.session is None
        manager.recheck(key)
        deadline = time.monotonic() + 15
        while time.monotonic() < deadline:
            manager.poll()
            task = manager.tasks[key]
            if task.error:
                pytest.fail(task.error)
            if task.paused and not task.checking:
                break
            time.sleep(0.1)
        task = manager.tasks[key]
        assert task.paused and not task.checking
        assert task.handle.status().flags & lt.torrent_flags.paused
        row = manager.rows()[0]
        assert row["state"] == ("complete" if complete else "paused")
        assert (row["progress"] == 100) == complete
        assert (folder / source.name).read_bytes()[:len(data)] == data
    finally:
        manager.close()


def test_native_recheck_magnet_without_metadata_does_not_connect(tmp_path):
    lt = pytest.importorskip("libtorrent")
    manager = Engine(tmp_path / "state", lt)
    try:
        key = manager.add(MAGNET, "magnet", tmp_path)
        with pytest.raises(ValueError, match="Magnet metadata unavailable"):
            manager.recheck(key)
        assert manager.session is None
        assert manager.tasks[key].paused
    finally:
        manager.close()


def test_manager_settings_validation():
    assert cache.manager_settings({"active": 0, "down": -1, "up": True}) == {
        "active": 2, "down": 0, "up": 0,
    }
    assert cache.task_settings({"selected": [3, 1, 3], "priority": 5})["selected"] == [1, 3]


def test_cache_atomic_and_corrupt(tmp_path):
    path = tmp_path / "state.json"
    cache.save_json(path, {"done": 123})
    assert cache.load_json(path) == {"done": 123}
    assert path.stat().st_mode & 0o777 == 0o600
    path.write_text("broken")
    assert cache.load_json(path) == {}


def test_native_queue_priority_and_persisted_limits(tmp_path):
    lt = pytest.importorskip("libtorrent")
    settings = {"enable_dht": False, "enable_lsd": False, "listen_interfaces": "127.0.0.1:0"}
    state = tmp_path / "state"
    manager = Engine(state, lt, settings)
    try:
        manager.configure(1, 123, 45)
        keys = [
            manager.add("magnet:?xt=urn:btih:" + char * 40, "magnet", tmp_path)
            for char in "abc"
        ]
        manager.resume(keys[0])
        manager.resume(keys[1])
        manager.set_priority(keys[2], 5)
        manager.resume(keys[2])
        assert manager.tasks[keys[1]].handle is None
        assert manager.tasks[keys[2]].handle is None
        manager.pause(keys[0])
        manager.poll()
        assert manager.tasks[keys[2]].handle is not None
        assert manager.tasks[keys[1]].handle is None
    finally:
        manager.close()
    manager = Engine(state, lt, settings)
    try:
        assert manager.settings == {"active": 1, "down": 123, "up": 45}
        assert manager.tasks[keys[2]].preferences["priority"] == 5
        assert all(t.paused and not t.requested for t in manager.tasks.values())
        assert manager.session is None
    finally:
        manager.close()


def test_native_file_selection_persists(tmp_path):
    lt = pytest.importorskip("libtorrent")
    source = tmp_path / "files"
    source.mkdir()
    (source / "a.txt").write_bytes(b"a" * 16384)
    (source / "b.txt").write_bytes(b"b" * 32768)
    data = make_torrent(lt, source, tmp_path)
    metainfo = tmp_path / "multi.torrent"
    metainfo.write_bytes(data)
    state = tmp_path / "state"
    manager = Engine(state, lt)
    try:
        key = manager.add(str(metainfo), "torrent", tmp_path)
        rows = manager.file_rows(key)
        assert len(rows) == 2
        selected = [row[0] for row in rows if row[1].endswith("b.txt")]
        manager.select_files(key, selected)
        assert manager.tasks[key].preferences["total"] == 32768
        with pytest.raises(ValueError):
            manager.select_files(key, [])
    finally:
        manager.close()
    manager = Engine(state, lt)
    try:
        assert [row[0] for row in manager.file_rows(key) if row[3]] == selected
        assert manager.session is None
    finally:
        manager.close()


def test_native_cached_magnet_metadata(tmp_path):
    lt = pytest.importorskip("libtorrent")
    source = tmp_path / "fixture.txt"
    source.write_bytes(b"metadata cache test" * 4096)
    data = make_torrent(lt, source, tmp_path)
    info = (lt.load_torrent_buffer(data).ti
            if hasattr(lt, "load_torrent_buffer") else lt.torrent_info(lt.bdecode(data)))
    state = tmp_path / "state"
    manager = Engine(state, lt)
    try:
        key = manager.add("magnet:?xt=urn:btih:" + str(info.info_hashes().v1), "magnet", tmp_path)
        task = manager.tasks[key]
        params = lt.add_torrent_params()
        params.ti = info
        params.save_path = task.record.folder
        cache.atomic_write(manager.task_path(task, ".resume"), lt.write_resume_data_buf(params))
        assert len(manager.file_rows(key)) == 1
        assert manager.session is None
    finally:
        manager.close()
    manager = Engine(state, lt)
    try:
        assert len(manager.file_rows(key)) == 1
        assert manager.session is None
    finally:
        manager.close()


def test_completion_between_poll_and_rows(monkeypatch):
    """A pause flag alone cannot publish a completed download."""
    status = SimpleNamespace(
        errc=SimpleNamespace(value=lambda: 0),
        name="fixture", progress=0.9, has_metadata=True, flags=0,
        total_wanted_done=90, total_wanted=100, is_finished=False,
        is_seeding=False, download_rate=0, upload_rate=0, num_peers=0,
        num_seeds=0, state="downloading", download_payload_rate=0,
    )
    pauses, flushes = [], []
    handle = SimpleNamespace(
        status=lambda: status, pause=lambda: pauses.append(True),
        flush_cache=lambda: flushes.append(True),
    )
    task = engine.Task(
        SimpleNamespace(name="fixture", folder="/tmp/fixture"), frozenset(),
        handle=handle, approved=True, paused=False, requested=True,
    )
    manager = object.__new__(Engine)
    manager.tasks = {"fixture": task}

    class FlushedAlert:
        def __init__(self, handle):
            self.handle = handle

    alerts = []
    manager.session = SimpleNamespace(pop_alerts=lambda: [alerts.pop(0)] if alerts else [])
    manager.lt = SimpleNamespace(
        save_resume_data_alert=type("SaveAlert", (), {}),
        save_resume_data_failed_alert=type("SaveFailedAlert", (), {}),
        cache_flushed_alert=FlushedAlert,
        torrent_flags=SimpleNamespace(paused=1),
    )
    manager.settings = {"active": 1}
    monkeypatch.setattr(manager, "request_save", lambda _task: None)
    manager.poll()
    status.is_finished = status.is_seeding = True
    status.progress = 1.0
    status.total_wanted_done = 100
    assert manager.rows()[0]["state"] == "finishing"
    manager.poll()
    assert task.paused and not task.requested
    assert pauses == [True]
    assert not flushes
    # No native pause notification is required, only the observed paused flag.
    status.flags = 1
    manager.poll()
    manager.poll()
    assert flushes == [True]
    assert manager.rows()[0]["state"] == "finishing"
    assert not manager.rows()[0]["analysis_ready"]
    # A resume/recheck invalidates an outstanding flush. Its late reply must
    # not satisfy the next pause, even if the native flag is already paused.
    manager.invalidate_disk(task)
    alerts.append(FlushedAlert(handle))
    manager.poll()
    assert flushes == [True, True]
    assert not task.disk_ready
    assert not manager.rows()[0]["analysis_ready"]
    alerts.append(FlushedAlert(handle))
    manager.poll()
    row = manager.rows()[0]
    assert row["state"] == "complete"
    assert row["analysis_ready"]
    assert task.disk_ready and not task.flush_pending
    assert pauses == [True]


def test_engine_secure_lock_and_contention(tmp_path):
    root = tmp_path / "state"
    manager = Engine(root, SimpleNamespace())
    try:
        assert (root / ".lock").stat().st_mode & 0o777 == 0o600
        with pytest.raises(BlockingIOError):
            Engine(root, SimpleNamespace())
    finally:
        manager.close()
    reopened = Engine(root, SimpleNamespace())
    reopened.close()


@pytest.mark.parametrize("kind", ["symlink", "hardlink", "fifo", "writable"])
def test_engine_rejects_unsafe_lock(tmp_path, kind):
    root = tmp_path / "state"
    root.mkdir()
    outside = tmp_path / "outside"
    outside.write_text("unchanged")
    lock = root / ".lock"
    if kind == "symlink":
        lock.symlink_to(outside)
    elif kind == "hardlink":
        os.link(outside, lock)
    elif kind == "fifo":
        os.mkfifo(lock)
    else:
        lock.touch()
        lock.chmod(0o666)
    with pytest.raises((OSError, ValueError)):
        Engine(root, SimpleNamespace())
    assert outside.read_text() == "unchanged"
