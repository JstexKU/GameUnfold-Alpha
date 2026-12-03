"""Explicit offline removal of reviewed orphan download cache files."""
import fcntl
import os
import stat
import time
from pathlib import Path

from gameunfold.downloads.store import Store
from gameunfold.storage.cleanup_review import CACHE_NAME, MIN_AGE
from gameunfold.storage.save_backups import identity, open_directory


def remove_orphan_cache(root, item, *, confirmed=False, now=None):
    """Return logical bytes removed; refuse while the download engine owns its lock.

    This is an offline operation, not a guarantee against unrelated same-user writers.
    """
    root = Path(root)
    cache = root / "cache"
    path = Path(item.path)
    match = CACHE_NAME.fullmatch(path.name)
    if (not confirmed or item.category != "download_cache" or item.status != "candidate"
            or item.file_identity is None or path.parent != cache or not match):
        raise ValueError("Explicit reviewed orphan cache candidate required")
    with open_directory(root) as root_fd:
        root_info = os.fstat(root_fd)
        if root_info.st_uid != os.geteuid() or root_info.st_mode & 0o022:
            raise ValueError("Unsafe download root")
        lock_fd = os.open(
            ".lock", os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW | os.O_NONBLOCK,
            0o600, dir_fd=root_fd,
        )
        try:
            lock_info = os.fstat(lock_fd)
            if (not stat.S_ISREG(lock_info.st_mode) or lock_info.st_nlink != 1
                    or lock_info.st_uid != os.geteuid() or lock_info.st_mode & 0o022):
                raise ValueError("Unsafe download lock")
            fcntl.flock(lock_fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            current_lock = os.stat(".lock", dir_fd=root_fd, follow_symlinks=False)
            if (current_lock.st_dev, current_lock.st_ino) != (lock_info.st_dev, lock_info.st_ino):
                raise ValueError("Download lock changed")
            records, errors = Store(root).load()
            if errors or any(record.key == match[1] for record in records):
                raise ValueError("Download references changed or unavailable")
            # Also reject a matching record entry that appeared after loading.
            try:
                os.stat(match[1] + ".json", dir_fd=root_fd, follow_symlinks=False)
            except FileNotFoundError:
                pass
            else:
                raise ValueError("Download record exists")
            with open_directory(cache) as cache_fd:
                cache_info = os.fstat(cache_fd)
                if cache_info.st_uid != os.geteuid() or cache_info.st_mode & 0o022:
                    raise ValueError("Unsafe download cache")
                current = os.stat(path.name, dir_fd=cache_fd, follow_symlinks=False)
                clock = time.time() if now is None else now
                if (not stat.S_ISREG(current.st_mode) or current.st_nlink != 1
                        or current.st_uid != os.getuid()
                        or clock - current.st_mtime < MIN_AGE
                        or identity(current) != item.file_identity):
                    raise ValueError("Cache candidate changed or is unsafe")
                with open_directory(root) as check_fd:
                    if identity(os.fstat(check_fd)) != identity(os.fstat(root_fd)):
                        raise ValueError("Download root changed")
                if identity(os.stat(path.name, dir_fd=cache_fd,
                                    follow_symlinks=False)) != item.file_identity:
                    raise ValueError("Cache candidate changed")
                os.unlink(path.name, dir_fd=cache_fd)
                return current.st_size
        finally:
            os.close(lock_fd)
