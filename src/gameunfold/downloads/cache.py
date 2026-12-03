"""Bounded private cache and download preferences, separate from source records."""
import json
import os
import stat
import tempfile
from pathlib import Path

LIMIT = 64 * 1024**2


def read_bytes(path, limit=LIMIT):
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "rb") as handle:
        if not stat.S_ISREG(os.fstat(handle.fileno()).st_mode):
            raise ValueError("Invalid cache file")
        data = handle.read(limit + 1)
    if len(data) > limit:
        raise ValueError("Cache file too large")
    return data


def atomic_write(path, data):
    if len(data) > LIMIT:
        raise ValueError("Cache file too large")
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as handle:
        temporary = Path(handle.name)
        try:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
            temporary.replace(path)
        finally:
            temporary.unlink(missing_ok=True)


def load_json(path):
    try:
        data = json.loads(read_bytes(path, 2 * 1024**2))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def save_json(path, data):
    atomic_write(path, json.dumps(data, ensure_ascii=False).encode("utf-8"))


def integer(value, default, low, high):
    return value if type(value) is int and low <= value <= high else default


def task_settings(data):
    selected = data.get("selected")
    if not isinstance(selected, list) or not all(
        type(i) is int and 0 <= i < 100_000 for i in selected
    ):
        selected = None
    return {
        "priority": integer(data.get("priority"), 0, -10, 10),
        "selected": sorted(set(selected)) if selected is not None else None,
        "done": integer(data.get("done"), 0, 0, 2**63 - 1),
        "total": integer(data.get("total"), 0, 0, 2**63 - 1),
    }


def manager_settings(data):
    return {
        "active": integer(data.get("active"), 2, 1, 16),
        "down": integer(data.get("down"), 0, 0, 2_000_000),
        "up": integer(data.get("up"), 0, 0, 2_000_000),
    }
