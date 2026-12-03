"""Read bounded local Steam cover images without touching the Steam cache."""
import os
import stat
from pathlib import Path

from gameunfold.library.steam import default_roots

MAX_IMAGE = 20 * 1024**2
MAX_CACHE_ENTRIES = 128
PORTRAIT_NAMES = tuple(
    f"{stem}{suffix}.{extension}"
    for suffix in ("", "_english", "_russian")
    for stem in ("library_600x900", "library_600x900_2x", "library_capsule")
    for extension in ("jpg", "png", "jpeg")
)


def read_image(path):
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "rb") as handle:
        info = os.fstat(handle.fileno())
        if not stat.S_ISREG(info.st_mode) or not 0 < info.st_size <= MAX_IMAGE:
            return None
        raw = handle.read(MAX_IMAGE + 1)
        if len(raw) > MAX_IMAGE:
            return None
        if raw.startswith((b"\xff\xd8\xff", b"\x89PNG\r\n\x1a\n")):
            return raw
    return None


def local_cover(game, roots=None):
    if type(game.app_id) is not int or not 1 <= game.app_id <= 2**32 - 1:
        return None
    app_id = str(game.app_id)
    seen = set()
    roots = (*default_roots(), game.library) if roots is None else roots
    for root in roots:
        try:
            root = Path(root).resolve(strict=True)
            cache = root / "appcache/librarycache"
            if cache in seen or cache.resolve(strict=True) != cache:
                continue
            seen.add(cache)
            candidates = [cache / f"{app_id}_{name}" for name in PORTRAIT_NAMES]
            app = cache / app_id
            if app.is_dir() and app.resolve(strict=True) == app:
                candidates.extend(app / name for name in PORTRAIT_NAMES)
                folders = []
                with os.scandir(app) as entries:
                    for index, entry in enumerate(entries):
                        if index >= MAX_CACHE_ENTRIES:
                            break
                        if entry.is_dir(follow_symlinks=False):
                            folders.append(Path(entry.path))
                candidates.extend(folder / name for folder in sorted(folders) for name in PORTRAIT_NAMES)
            for path in candidates:
                try:
                    if path.parent.resolve(strict=True) != path.parent:
                        continue
                    raw = read_image(path)
                    if raw is not None:
                        return raw
                except (OSError, ValueError, RuntimeError):
                    continue
        except (OSError, ValueError, RuntimeError):
            continue
    return None
