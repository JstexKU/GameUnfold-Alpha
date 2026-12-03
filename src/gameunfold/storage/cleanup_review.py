"""Advisory cleanup review; never remove files or infer that data is disposable."""
import os
import re
import stat
import time
from dataclasses import dataclass
from pathlib import Path

from gameunfold.library.runner_refs import runner_references
from gameunfold.storage.save_backups import check_cancel, identity, open_directory

MAX_REVIEW = 128
MAX_SCAN = 10000
MIN_AGE = 7 * 86400
CACHE_NAME = re.compile(r"([a-f0-9]{32})\.(?:json|resume)")
TEMP_NAME = re.compile(r"\.install-[a-z0-9_]{8}")


@dataclass(frozen=True)
class ReviewItem:
    category: str
    path: Path
    status: str
    detail: str = ""
    logical: int | None = None
    file_identity: tuple[int, ...] | None = None


@dataclass(frozen=True)
class Review:
    rows: tuple[ReviewItem, ...] = ()
    limited: bool = False


def directory_entries(path, cancelled):
    """Bounded metadata-only listing, reject symlink ancestors."""
    result = []
    try:
        with open_directory(path) as fd, os.scandir(fd) as listing:
            for index, item in enumerate(listing):
                check_cancel(cancelled)
                if index >= MAX_SCAN:
                    return result, True
                try:
                    info = item.stat(follow_symlinks=False)
                except OSError:
                    return result, True
                result.append((item.name, info))
    except FileNotFoundError:
        return [], False
    except InterruptedError:
        raise
    except (OSError, ValueError):
        return [], True
    return result, False


def review(paths, runner_root, runners, games, downloads, download_root, preferred,
           cancelled=lambda: False, *, library_complete=True, downloads_complete=True,
           now=None, references=runner_references):
    """A candidate is advisory only. External use and concurrent changes are unknown."""
    runner_root = Path(runner_root)
    download_root = Path(download_root)
    now = time.time() if now is None else now
    rows = []
    limited = not library_complete or not downloads_complete
    for runner in runners:
        check_cancel(cancelled)
        if len(rows) >= MAX_REVIEW:
            limited = True
            break
        if runner.source != "managed":
            continue
        path = Path(runner.path)
        try:
            if path.parent != runner_root.resolve() or path.is_symlink():
                raise ValueError("Unexpected managed runner path")
            if preferred and Path(preferred).resolve() == path:
                rows.append(ReviewItem("runner", path, "protected", "Default version"))
                continue
            if not library_complete:
                rows.append(ReviewItem("runner", path, "unknown", "Library references incomplete"))
                continue
            users = references(path, games, paths.data / "prefixes/games", paths.state / "installations")
            check_cancel(cancelled)
            status = "protected" if users else "candidate"
            detail = "; ".join(users) if users else "No known local references"
            rows.append(ReviewItem("runner", path, status, detail))
        except InterruptedError:
            raise
        except (OSError, ValueError, RuntimeError):
            rows.append(ReviewItem("runner", path, "unknown", "Reference check unavailable"))
            limited = True

    if downloads_complete:
        known = {record.key for record in downloads}
        entries, incomplete = directory_entries(download_root / "cache", cancelled)
        limited |= incomplete
        for name, info in entries:
            check_cancel(cancelled)
            if len(rows) >= MAX_REVIEW:
                limited = True
                break
            match = CACHE_NAME.fullmatch(name)
            if (match and match[1] not in known and stat.S_ISREG(info.st_mode)
                    and info.st_nlink == 1 and now - info.st_mtime >= MIN_AGE):
                rows.append(ReviewItem(
                    "download_cache", download_root / "cache" / name,
                    "candidate", "No download record; cache older than seven days", info.st_size,
                    identity(info),
                ))

    entries, incomplete = directory_entries(runner_root, cancelled)
    limited |= incomplete
    for name, info in entries:
        check_cancel(cancelled)
        if len(rows) >= MAX_REVIEW:
            limited = True
            break
        if (TEMP_NAME.fullmatch(name) and stat.S_ISDIR(info.st_mode)
                and now - info.st_mtime >= MIN_AGE):
            rows.append(ReviewItem(
                "staging", runner_root / name, "review_only",
                "Old installation staging; may contain recoverable data",
            ))
    return Review(tuple(rows), limited)
