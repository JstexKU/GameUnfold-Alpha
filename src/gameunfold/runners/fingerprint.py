"""Bounded, local evidence for comparing game sessions; not an authenticity check."""
import hashlib
import os
import re
import stat
from pathlib import Path

MAX_HASH_BYTES = 256 * 1024**2


def digest_file(path, cancelled=lambda: False, limit=MAX_HASH_BYTES):
    """Hash a regular file in full, or return None if evidence is unavailable."""
    try:
        with os.fdopen(os.open(path, os.O_RDONLY | os.O_NONBLOCK), "rb") as handle:
            before = os.fstat(handle.fileno())
            if not stat.S_ISREG(before.st_mode) or before.st_size > limit:
                return None
            digest = hashlib.sha256()
            remaining = limit + 1
            while remaining:
                if cancelled():
                    return None
                block = handle.read(min(1024**2, remaining))
                if not block:
                    break
                digest.update(block)
                remaining -= len(block)
            after = os.fstat(handle.fileno())
            current = Path(path).stat()
            def identity(info):
                return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns
            if not remaining or identity(before) != identity(after):
                return None
            if identity(after) != identity(current):
                return None
            return digest.hexdigest()
    except OSError:
        return None


def driver_identity(driver, sys_root=Path("/sys")):
    """Read kernel module version/source identifier when exposed, not Mesa/Vulkan version."""
    if not driver or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", driver):
        return None
    module = sys_root / "module" / driver
    parts = []
    for name in ("version", "srcversion"):
        try:
            with (module / name).open("rb") as handle:
                value = handle.read(257).decode("ascii").strip()
            if re.fullmatch(r"[A-Za-z0-9_.+-]{1,128}", value):
                parts.append(f"{name}={value}")
        except (OSError, UnicodeError):
            continue
    return ";".join(parts) or None


def capture(executable, runner, driver, cancelled=lambda: False, sys_root=Path("/sys")):
    return {
        "executable_sha256": digest_file(executable, cancelled),
        "proton_sha256": digest_file(runner / "proton", cancelled),
        "wine_sha256": digest_file(runner / "files/bin/wine", cancelled),
        "gpu_module_identity": driver_identity(driver, sys_root),
    }
