"""Optional libtorrent 2.x adapter. All network activity is explicitly initiated."""
import base64
import importlib
import shutil
import time
from dataclasses import dataclass, field

from gameunfold.downloads.cache import (
    atomic_write,
    load_json,
    manager_settings,
    read_bytes,
    save_json,
    task_settings,
)

from gameunfold.downloads.store import (
    Store,
    magnet_source,
    torrent_source,
    validate_folder,
    validate_paths,
)

from gameunfold.runners.releases import managed_lock


def binding():
    module = importlib.import_module("libtorrent")
    version = getattr(module, "__version__", None) or getattr(module, "version", None)
    if not str(version).startswith("2."):
        raise RuntimeError("libtorrent 2.x Python bindings required")
    return module


@dataclass
class Task:
    record: object
    hashes: frozenset
    handle: object = None
    approved: bool = False
    paused: bool = True
    error: str = ""
    checking: bool = False
    requested: bool = False
    preferences: dict = field(default_factory=lambda: task_settings({}))
    pending_save: bool = False
    disk_ready: bool = False
    flush_pending: bool = False
    flush_valid: bool = False
    saved_at: float = 0.0


def hashes(params):
    info = params.ti.info_hashes() if params.ti is not None else params.info_hashes
    result = hash_values(info)
    if not result:
        raise ValueError("Torrent info hash missing")
    return frozenset(result)


class Engine:
    def __init__(self, root, lt=None, session_settings=None):
        self.lt = lt if lt is not None else binding()
        self.store = Store(root)
        self.session = None
        self.session_settings = session_settings or {}
        self.tasks = {}
        self.cache = self.store.root / "cache"
        self.lock = managed_lock(self.store.root)
        self.lock.__enter__()
        try:
            self.settings = manager_settings(load_json(self.cache / "settings.json"))
            records, self.errors = self.store.load()
            for record in records:
                try:
                    params = self.params(record.source, record.kind)
                    identity = hashes(params)
                    self.unique(identity)
                    task = Task(record, identity)
                    task.preferences = task_settings(load_json(self.task_path(task, ".json")))
                    cached = self.cached_params(task)
                    if cached is not None and cached.ti is not None:
                        task.hashes = hashes(cached)
                        self.unique(task.hashes)
                    self.tasks[record.key] = task
                except (OSError, ValueError, RuntimeError) as error:
                    self.errors.append(f"{record.key}: {error}")
        except BaseException:
            self.lock.__exit__(None, None, None)
            raise

    def params(self, source, kind):
        if kind == "magnet":
            return self.lt.parse_magnet_uri(magnet_source(source))
        data = base64.b64decode(source, validate=True)
        if hasattr(self.lt, "load_torrent_buffer"):
            return self.lt.load_torrent_buffer(data)
        params = self.lt.add_torrent_params()
        params.ti = self.lt.torrent_info(self.lt.bdecode(data))
        return params

    def task_path(self, task, suffix):
        return self.cache / (task.record.key + suffix)

    def cached_params(self, task):
        try:
            params = self.lt.read_resume_data(read_bytes(self.task_path(task, ".resume")))
            original = hashes(self.params(task.record.source, task.record.kind))
            if not original.issubset(hashes(params)):
                raise ValueError("Cached torrent identity mismatch")
            return params
        except (OSError, ValueError, RuntimeError, TypeError):
            return None

    def source_params(self, task, *, check_only=False):
        params = self.params(task.record.source, task.record.kind)
        cached = self.cached_params(task)
        if cached is not None:
            if params.ti is None:
                params.ti = cached.ti
            # Never import cached destination, file renames, flags, trackers or peer lists.
            if not check_only and params.ti is not None:
                try:
                    for name in ("have_pieces", "verified_pieces", "unfinished_pieces"):
                        if hasattr(cached, name) and hasattr(params, name):
                            setattr(params, name, getattr(cached, name))
                except (TypeError, ValueError, RuntimeError):
                    params = self.params(task.record.source, task.record.kind)
                    if params.ti is None:
                        params.ti = cached.ti
        return params

    def files(self, info):
        return info.layout() if hasattr(info, "layout") else info.files()

    def file_rows(self, key):
        task = self.tasks[key]
        info = (task.handle.torrent_file() if task.handle is not None
                else self.source_params(task, check_only=True).ti)
        if info is None:
            raise ValueError("Magnet metadata unavailable; resume to retrieve it")
        files = self.files(info)
        selected = task.preferences["selected"]
        return [(i, files.file_path(i), files.file_size(i), selected is None or i in selected)
                for i in range(files.num_files())
                if not files.file_flags(i) & self.lt.file_storage.flag_pad_file]

    def priorities(self, task, info):
        selected = task.preferences["selected"]
        if selected is None:
            return []
        files = self.files(info)
        valid = {i for i in range(files.num_files())
                 if not files.file_flags(i) & self.lt.file_storage.flag_pad_file}
        if not selected or not set(selected).issubset(valid):
            raise ValueError("Invalid file selection")
        return [4 if i in selected else 0 for i in range(files.num_files())]

    def select_files(self, key, selected):
        task = self.tasks[key]
        if not task.paused or task.checking or task.requested:
            raise ValueError("Pause the torrent before selecting files")
        rows = self.file_rows(key)
        valid = {row[0] for row in rows}
        if not selected or not set(selected).issubset(valid):
            raise ValueError("Select at least one valid file")
        task.preferences["selected"] = sorted(set(selected))
        task.preferences["done"] = 0
        task.preferences["total"] = sum(row[2] for row in rows if row[0] in selected)
        self.persist(task)
        if task.handle is not None:
            task.handle.prioritize_files(
                self.priorities(task, task.handle.torrent_file())
            )
            self.request_save(task)

    def configure(self, active, down, up):
        self.settings = manager_settings({"active": active, "down": down, "up": up})
        save_json(self.cache / "settings.json", self.settings)
        if self.session is not None:
            self.session.apply_settings(self.rate_settings())
        self.schedule()

    def rate_settings(self):
        return {"download_rate_limit": self.settings["down"] * 1024,
                "upload_rate_limit": self.settings["up"] * 1024}

    def set_priority(self, key, priority):
        if type(priority) is not int or not -10 <= priority <= 10:
            raise ValueError("Invalid queue priority")
        task = self.tasks[key]
        task.preferences["priority"] = priority
        self.persist(task)

    def persist(self, task):
        save_json(self.task_path(task, ".json"), task.preferences)

    def request_save(self, task):
        if task.handle is None or not task.approved or task.pending_save:
            return
        try:
            task.handle.save_resume_data(
                self.lt.torrent_handle.save_info_dict | self.lt.torrent_handle.flush_disk_cache
            )
            task.pending_save = True
        except (OSError, RuntimeError) as error:
            self.errors.append(str(error))
            task.saved_at = time.monotonic()

    @staticmethod
    def invalidate_disk(task):
        task.disk_ready = False
        # An outstanding request must be consumed before requesting another.
        task.flush_valid = False

    def request_flush(self, task):
        if task.disk_ready or task.flush_pending:
            return
        task.handle.flush_cache()
        task.flush_pending = True
        task.flush_valid = True

    def drain_alerts(self):
        if self.session is None:
            return
        for alert in self.session.pop_alerts():
            if not isinstance(alert, (self.lt.save_resume_data_alert,
                                      self.lt.save_resume_data_failed_alert,
                                      self.lt.cache_flushed_alert)):
                continue
            task = next((t for t in self.tasks.values() if t.handle == alert.handle), None)
            if task is None:
                continue
            if isinstance(alert, self.lt.cache_flushed_alert):
                if not task.flush_pending:
                    continue
                task.flush_pending = False
                if (task.flush_valid and (task.paused or task.checking)
                        and task.handle.status().flags & self.lt.torrent_flags.paused):
                    task.disk_ready = True
                    self.request_save(task)
                task.flush_valid = False
                continue
            task.pending_save = False
            task.saved_at = time.monotonic()
            if isinstance(alert, self.lt.save_resume_data_alert):
                try:
                    if not hashes(self.params(task.record.source, task.record.kind)).issubset(
                        hashes(alert.params)
                    ):
                        raise ValueError("Resume data identity mismatch")
                    atomic_write(
                        self.task_path(task, ".resume"),
                        self.lt.write_resume_data_buf(alert.params),
                    )
                    self.persist(task)
                except (OSError, ValueError, RuntimeError) as error:
                    self.errors.append(str(error))

    def check_space(self, task, info, done=0):
        folder = validate_folder(task.record)
        files = self.files(info)
        selected = task.preferences["selected"]
        remaining = sum(
            files.file_size(i) for i in range(files.num_files())
            if not files.file_flags(i) & self.lt.file_storage.flag_pad_file
            and (selected is None or i in selected)
        ) - done
        # Advisory conservative check; disk availability can change during transfer.
        if remaining > shutil.disk_usage(folder).free:
            raise ValueError("Insufficient free disk space for remaining files")

    def schedule(self):
        active = sum(not t.paused and not t.checking for t in self.tasks.values())
        waiting = sorted(
            (t for t in self.tasks.values() if t.requested and t.paused and not t.checking),
            key=lambda t: -t.preferences["priority"],
        )
        for task in waiting[:max(0, self.settings["active"] - active)]:
            try:
                self.start(task.record.key)
            except (OSError, ValueError, RuntimeError) as error:
                task.error = str(error)
                task.requested = False

    def unique(self, identity):
        if any(identity & task.hashes for task in self.tasks.values()):
            raise ValueError("Torrent already in downloads")

    def add(self, value, kind, parent):
        source = magnet_source(value) if kind == "magnet" else torrent_source(value)
        params = self.params(source, kind)
        identity = hashes(params)
        self.unique(identity)
        name = params.ti.name() if params.ti is not None else params.name or "Magnet"
        # Persist the source before any network activity.
        record = self.store.create(source, kind, parent, name)
        self.tasks[record.key] = Task(record, identity)
        return record.key

    def check_metadata(self, task, info):
        folder = validate_folder(task.record)
        validate_paths(folder, self.files(info), self.lt.file_storage.flag_symlink)
        identity = hashes_for_info(info)
        if any(identity & other.hashes for other in self.tasks.values() if other is not task):
            raise ValueError("Duplicate torrent metadata")
        task.hashes = identity
        task.approved = True

    def resume(self, key):
        task = self.tasks[key]
        task.requested = True
        if not task.paused:
            self.start(key)
        else:
            self.schedule()

    def start(self, key, *, check_only=False):
        self.drain_alerts()
        task = self.tasks[key]
        validate_folder(task.record)
        self.invalidate_disk(task)
        if task.error and task.handle is not None:
            self.session.remove_torrent(task.handle)
            task.handle = None
            task.pending_save = False
            task.flush_pending = False
        task.error = ""
        if task.handle is None:
            params = self.source_params(task, check_only=check_only)
            flags = self.lt.torrent_flags
            if check_only and params.ti is None:
                raise ValueError("Magnet metadata unavailable; resume to retrieve it")
            params.save_path = task.record.folder
            params.flags |= flags.duplicate_is_error
            params.flags &= ~(flags.auto_managed | flags.paused | flags.seed_mode)
            params.flags |= flags.upload_mode
            if check_only:
                params.flags |= flags.stop_when_ready
            task.approved = False
            if params.ti is not None:
                self.check_metadata(task, params.ti)
                if not check_only:
                    self.check_space(task, params.ti, task.preferences["done"])
                params.file_priorities = self.priorities(task, params.ti)
                params.flags &= ~flags.upload_mode
            if self.session is None:
                self.session = self.lt.session({
                    "listen_interfaces": "0.0.0.0:0,[::]:0",
                    "enable_upnp": False, "enable_natpmp": False,
                    "alert_mask": int(
                        self.lt.alert.category_t.error_notification
                        | self.lt.alert.category_t.status_notification
                        | self.lt.alert.category_t.storage_notification
                    ),
                    **self.rate_settings(),
                    **self.session_settings,
                })
            task.handle = self.session.add_torrent(params)
        else:
            if task.approved:
                self.check_metadata(task, task.handle.torrent_file())
                status = task.handle.status()
                self.check_space(task, task.handle.torrent_file(), status.total_wanted_done)
            task.handle.unset_flags(self.lt.torrent_flags.stop_when_ready)
            task.handle.resume()
        task.paused = False
        task.checking = check_only
        task.requested = not check_only

    def pause(self, key):
        task = self.tasks[key]
        if task.handle is not None:
            if not task.paused or task.checking:
                self.invalidate_disk(task)
            task.handle.pause()
        task.paused = True
        task.checking = False
        task.requested = False
        self.request_save(task)

    def recheck(self, key):
        task = self.tasks[key]
        if task.handle is None or task.error:
            self.start(key, check_only=True)
            return
        if not task.approved:
            raise ValueError("Magnet metadata unavailable; resume to retrieve it")
        self.check_metadata(task, task.handle.torrent_file())
        flags = self.lt.torrent_flags
        self.drain_alerts()
        self.invalidate_disk(task)
        task.handle.force_recheck()
        if task.paused:
            task.requested = False
            task.handle.set_flags(
                flags.stop_when_ready, flags.stop_when_ready | flags.paused,
            )
            task.checking = True
            task.paused = False

    def poll(self):
        self.drain_alerts()
        for key, task in self.tasks.items():
            if task.handle is None or task.error:
                continue
            try:
                status = task.handle.status()
                if status.errc.value():
                    raise RuntimeError(status.errc.message())
                if status.has_metadata and not task.approved:
                    self.check_metadata(task, task.handle.torrent_file())
                    self.check_space(task, task.handle.torrent_file(), status.total_wanted_done)
                    priorities = self.priorities(task, task.handle.torrent_file())
                    if priorities:
                        task.handle.prioritize_files(priorities)
                    self.request_save(task)
                    task.handle.unset_flags(self.lt.torrent_flags.upload_mode)
                if status.has_metadata and task.approved:
                    task.preferences.update(
                        done=status.total_wanted_done, total=status.total_wanted,
                    )
                    if time.monotonic() - task.saved_at >= 15:
                        self.request_save(task)
                # Request an explicit disk barrier after native pause, even when
                # a pause notification was absent or arrived before this poll.
                if ((task.paused or task.checking) and task.approved
                        and status.flags & self.lt.torrent_flags.paused):
                    self.request_flush(task)
                if (task.checking and task.disk_ready
                        and status.flags & self.lt.torrent_flags.paused):
                    task.checking = False
                    task.paused = True
                    task.requested = False
                    self.request_save(task)
                if task.approved and status.is_finished and not task.paused and not task.checking:
                    self.pause(key)
            except (OSError, ValueError, RuntimeError) as error:
                task.error = str(error)
                self.pause(key)
        self.schedule()

    def analysis_folder(self, key):
        task = self.tasks[key]
        if task.handle is None or task.error or not task.approved or task.checking:
            return None
        status = task.handle.status()
        if (not task.paused or not task.disk_ready
                or not status.is_seeding or status.errc.value()):
            return None
        return validate_folder(task.record)

    def rows(self):
        rows = []
        for key, task in self.tasks.items():
            total = task.preferences["total"]
            done = task.preferences["done"]
            row = {"key": key, "name": task.record.name, "folder": task.record.folder,
                   "state": "queued" if task.requested else "paused",
                   "progress": min(100, done * 100 / total) if total else None,
                   "cached": bool(total), "done": done, "total": total,
                   "analysis_ready": False,
                   "priority": task.preferences["priority"], "down": 0, "up": 0,
                   "peers": 0, "seeds": 0, "eta": None, "error": task.error}
            if task.handle is not None and not task.error:
                status = task.handle.status()
                row.update(
                    name=status.name or task.record.name,
                    progress=status.progress * 100 if status.has_metadata else None,
                    cached=False, done=status.total_wanted_done, total=status.total_wanted,
                    analysis_ready=bool(task.approved and task.paused and task.disk_ready
                                        and not task.checking and status.is_seeding
                                        and not status.errc.value()),
                    down=status.download_rate, up=status.upload_rate,
                    peers=status.num_peers, seeds=status.num_seeds,
                    state="checking_files" if task.checking else
                    ("complete" if task.paused and task.disk_ready else "finishing")
                    if status.is_finished else
                    "queued" if task.requested and task.paused else
                    "paused" if task.paused else str(status.state),
                )
                if status.download_payload_rate > 0 and status.has_metadata:
                    row["eta"] = max(0, status.total_wanted - status.total_wanted_done) // (
                        status.download_payload_rate
                    )
            if task.error:
                row["state"] = "error"
            rows.append(row)
        return rows

    def remove(self, key):
        task = self.tasks[key]
        self.store.remove(key)
        if task.handle is not None:
            self.session.remove_torrent(task.handle)  # Never pass delete_files.
        del self.tasks[key]
        for suffix in (".json", ".resume"):
            self.task_path(task, suffix).unlink(missing_ok=True)

    def close(self):
        if self.session is not None:
            self.session.pause()
            for task in self.tasks.values():
                self.request_save(task)
            deadline = time.monotonic() + 5
            while any(t.pending_save for t in self.tasks.values()) and time.monotonic() < deadline:
                self.drain_alerts()
                time.sleep(0.05)
            for task in self.tasks.values():
                try:
                    self.persist(task)
                except OSError as error:
                    self.errors.append(str(error))
            for task in self.tasks.values():
                if task.handle is not None:
                    self.session.remove_torrent(task.handle)
                    task.handle = None
            self.session = None
        self.lock.__exit__(None, None, None)


def hashes_for_info(info):
    return hash_values(info.info_hashes())


def hash_values(identity):
    result = set()
    if identity.has_v1():
        result.add(str(identity.v1))
    if identity.has_v2():
        result.add(str(identity.v2))
    return frozenset(result)
