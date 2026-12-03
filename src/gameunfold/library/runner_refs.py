"""Conservative managed runner removal guard for local games and receipts."""
import json
import os
import re
import stat
from pathlib import Path

from gameunfold.runners.prefix import Prefix, read_runner_marker, safe_directory

MAX_ENTRIES = 10000


def entries(root):
    safe_directory(root)
    if not root.exists():
        return
    for index, entry in enumerate(root.iterdir()):
        if index >= MAX_ENTRIES:
            raise ValueError("Runner reference scan exceeds limit")
        if re.fullmatch(r"[a-f0-9]{32}", entry.name):
            safe_directory(entry)
            yield entry


def receipt_runner(path):
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except FileNotFoundError:
        return None
    with os.fdopen(fd, "rb") as handle:
        if not stat.S_ISREG(os.fstat(handle.fileno()).st_mode):
            raise ValueError("Invalid installation receipt")
        raw = handle.read(1048577)
    if len(raw) > 1048576:
        raise ValueError("Oversized installation receipt")
    data = json.loads(raw)
    if not isinstance(data, dict) or data.get("schema") != 1:
        raise ValueError("Invalid installation receipt")
    runner = data.get("runner")
    if not isinstance(runner, str) or not Path(runner).is_absolute():
        raise ValueError("Invalid installation receipt runner")
    return runner


def runner_references(candidate, games, default_root, receipt_root=None):
    """Read current references under the caller's managed runner lock."""
    candidate = Path(candidate).resolve()
    users = []
    known = set()
    roots = {Path(default_root).resolve()}

    def matches(value):
        return bool(value and Path(value).resolve() == candidate)

    def inspect(prefix, title):
        prefix.check()
        if matches(prefix.last_runner()):
            users.append(f"{title} (live prefix)")
        for snapshot in prefix.snapshots():
            if matches(read_runner_marker(snapshot / "runner.txt")):
                users.append(f"{title} (snapshot)")

    for game in games:
        if matches(game.runner):
            users.append(f"{game.title} (library)")
        root = Path(game.prefix_root) if game.prefix_root else Path(default_root)
        if game.prefix_root and not root.is_dir():
            raise ValueError(f"Prefix storage unavailable: {game.title}")
        root = root.resolve()
        roots.add(root)
        known.add((root, game.prefix_key))
        inspect(Prefix(root, game.prefix_key), game.title)
    for root in sorted(roots):
        for entry in entries(root):
            if (root, entry.name) not in known:
                inspect(Prefix(root, entry.name), f"Unregistered prefix {entry.name}")
    if receipt_root is not None:
        for entry in entries(Path(receipt_root)):
            if matches(receipt_runner(entry / "receipt.json")):
                users.append(f"Installation receipt {entry.name}")
    return list(dict.fromkeys(users))
