"""Validate stored installation receipts and bind a game to the original prefix."""
import json
import os
import re
import stat
from dataclasses import dataclass
from pathlib import Path

from gameunfold.downloads.analysis import classify
from gameunfold.downloads.candidates import is_helper
from gameunfold.runners.install import EXCLUDED_DRIVE_DIRS, installed_roots, source_path
from gameunfold.runners.prefix import Prefix
from gameunfold.runners.proton import valid_proton
from gameunfold.runners.releases import managed_lock

KEY = re.compile(r"[a-f0-9]{32}")
MAX_RECEIPT = 256 * 1024


@dataclass(frozen=True)
class Installed:
    key: str
    root: Path
    prefix: Path
    runner: Path
    source: str


def read_installation(state, key):
    if not KEY.fullmatch(key):
        raise ValueError("Invalid installation identity")
    state = Path(state)
    folder = state / key
    if state.is_symlink() or folder.is_symlink():
        raise ValueError("Unexpected installation record link")
    path = folder / "receipt.json"
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or info.st_size > MAX_RECEIPT:
            raise ValueError("Invalid installation receipt")
        raw = os.read(fd, MAX_RECEIPT + 1)
        if len(raw) > MAX_RECEIPT:
            raise ValueError("Installation receipt too large")
        data = json.loads(raw)
    finally:
        os.close(fd)
    if not isinstance(data, dict) or data.get("schema") != 1 or data.get("key") != key:
        raise ValueError("Invalid installation receipt")
    if data.get("status") != "exit_zero" or data.get("exit_code") != 0:
        raise ValueError("Installation did not complete with exit code 0")
    for field in ("prefix_root", "prefix", "runner", "source"):
        if not isinstance(data.get(field), str) or not Path(data[field]).is_absolute():
            raise ValueError("Invalid installation receipt path")
    root = Path(data["prefix_root"]).resolve(strict=True)
    if root != Path(data["prefix_root"]):
        raise ValueError("Original prefix storage path changed")
    manager = Prefix(root, key)
    manager.check()
    if not manager.path.is_dir() or manager.path != Path(data["prefix"]):
        raise ValueError("Original prefix unavailable or changed")
    runner = Path(data["runner"]).resolve(strict=True)
    if not valid_proton(runner) or manager.last_runner() != str(runner):
        raise ValueError("Original Proton unavailable or changed")
    return Installed(key, root, manager.path, runner, data["source"])


def list_installations(state, limit=500):
    records = []
    state = Path(state)
    if state.is_symlink() or not state.is_dir():
        return ()
    with os.scandir(state) as entries:
        for index, entry in enumerate(entries):
            if index >= limit:
                break
            if not KEY.fullmatch(entry.name) or not entry.is_dir(follow_symlinks=False):
                continue
            try:
                records.append(read_installation(state, entry.name))
            except (OSError, ValueError, RuntimeError):
                continue
    return tuple(sorted(records, key=lambda r: (r.source.casefold(), r.key)))


def prefix_identity(path):
    parts = Path(path).parts
    for i in range(len(parts) - 2):
        if KEY.fullmatch(parts[i]) and parts[i + 1:i + 3] == ("live", "prefix"):
            return parts[i]
    return None


def validate_candidate(root, relative):
    source, _ = source_path(root, relative)
    fd = os.open(source, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode):
            raise ValueError("Not a regular executable")
        result = classify(fd, source.name, info)
    finally:
        os.close(fd)
    if not result or result[0] != "windows" or is_helper(relative):
        raise ValueError("Selected file is not a Windows game candidate")
    return source


def adopt(library, state, key, executable, title, managed):
    with managed_lock(managed):
        record = read_installation(state, key)
        executable = Path(executable)
        if not executable.is_absolute() or not executable.is_relative_to(record.prefix):
            raise ValueError("Game must be inside the original installation prefix")
        relative = executable.relative_to(record.prefix)
        parts = relative.parts
        if parts[:1] == ("pfx",):
            parts = parts[1:]
        if (
            len(parts) < 3 or parts[0] != "drive_c"
            or parts[1].casefold() in EXCLUDED_DRIVE_DIRS
        ):
            raise ValueError("Select an executable from an installed application directory")
        source = validate_candidate(record.prefix, str(relative))
        return library.adopt_installation(title, source, record.runner, record.root, record.key)


def scan_roots(state, key):
    return installed_roots(read_installation(state, key).prefix)
