"""Read-only, bounded inventory of GameUnfold-generated launch artifacts."""
import os
import re
import stat
from pathlib import Path

NAME = re.compile(r"[0-9]{8}-[0-9]{6}-[a-f0-9]{32}")
MAX_ENTRIES = 10000
SUFFIXES = {
    ".log": "launch", ".gpu.json": "reports", ".mangohud": "telemetry",
    ".proton": "proton",
}


def inventory(root, cancelled=lambda: False, limit=MAX_ENTRIES):
    """Count regular files without following links; no deletion or inferred ownership."""
    root = Path(root)
    result = {name: {"files": 0, "bytes": 0} for name in SUFFIXES.values()}
    result["limited"] = False
    count = 0
    seen = set()

    def visit(fd, category=None):
        nonlocal count
        with os.scandir(fd) as entries:
            for entry in entries:
                if cancelled() or count >= limit:
                    result["limited"] = True
                    return
                count += 1
                kind = category
                if kind is None:
                    kind = next((value for suffix, value in SUFFIXES.items()
                                 if entry.name.endswith(suffix)
                                 and NAME.fullmatch(entry.name[:-len(suffix)])), None)
                    if kind is None:
                        continue
                try:
                    info = entry.stat(follow_symlinks=False)
                    if stat.S_ISREG(info.st_mode):
                        identity = info.st_dev, info.st_ino
                        if identity not in seen:
                            seen.add(identity)
                            result[kind]["files"] += 1
                            result[kind]["bytes"] += info.st_size
                    elif stat.S_ISDIR(info.st_mode) and category is None:
                        if kind not in ("telemetry", "proton"):
                            continue
                        child = os.open(entry.name, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW,
                                        dir_fd=fd)
                        try:
                            visit(child, kind)
                        finally:
                            os.close(child)
                    elif stat.S_ISDIR(info.st_mode):
                        result["limited"] = True
                except OSError:
                    result["limited"] = True

    try:
        fd = os.open(root, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    except FileNotFoundError:
        return result
    try:
        visit(fd)
    finally:
        os.close(fd)
    return result
