"""Non-destructive retention: archive excess automatic copies only after review."""
import ctypes
import os
from dataclasses import dataclass

from gameunfold.storage.save_backups import check_cancel, open_directory
from gameunfold.storage.save_restore import digest


@dataclass(frozen=True)
class ArchivePlan:
    game_key: str
    keep: int
    rows: tuple
    limited: bool


def review(backups, key, keep, cancelled=lambda: False):
    if type(keep) is not int or not 0 <= keep <= 50:
        raise ValueError("Invalid retention target")
    if keep == 0:
        return ArchivePlan(key, keep, (), False)
    history = backups.history(key, cancelled)
    counts = {}
    candidates = []
    for row in history.rows:
        check_cancel(cancelled)
        if row.error or row.kind != "automatic" or row.name.startswith("archived-"):
            continue
        # Only verified active copies count toward the protected retention floor.
        # Corrupt copies are retained for inspection, not used to justify archiving.
        try:
            manifest = backups.verify(key, row.name, cancelled)
        except InterruptedError:
            raise
        except (OSError, ValueError, RecursionError):
            continue
        if manifest.get("kind") == "automatic" and manifest["source"] == row.source:
            counts[row.source] = counts.get(row.source, 0) + 1
            if counts[row.source] > keep:
                candidates.append((row.name, row.source, digest(manifest)))
    return ArchivePlan(key, keep, tuple(candidates), history.limited)


def rename_without_replace(fd, old, new):
    libc = ctypes.CDLL(None, use_errno=True)
    try:
        rename = libc.renameat2
    except AttributeError as error:
        raise OSError("Safe archive rename unavailable") from error
    rename.argtypes = [ctypes.c_int, ctypes.c_char_p, ctypes.c_int, ctypes.c_char_p, ctypes.c_uint]
    rename.restype = ctypes.c_int
    if rename(fd, os.fsencode(old), fd, os.fsencode(new), 1) != 0:
        code = ctypes.get_errno()
        raise OSError(code, os.strerror(code))


def archive(backups, confirmed, keep, cancelled=lambda: False):
    if not isinstance(confirmed, ArchivePlan):
        raise TypeError("Confirmed archive plan required")
    if review(backups, confirmed.game_key, keep, cancelled) != confirmed:
        raise ValueError("Archive plan changed; review again")
    if not confirmed.rows:
        return 0
    count = 0
    with open_directory(backups.directory(confirmed.game_key)) as fd:
        for name, source, fingerprint in confirmed.rows:
            check_cancel(cancelled)
            manifest = backups.verify(confirmed.game_key, name, cancelled)
            if (manifest.get("kind") != "automatic" or manifest["source"] != source
                    or digest(manifest) != fingerprint):
                raise ValueError("Archive candidate changed")
            rename_without_replace(fd, name, "archived-" + name)
            os.fsync(fd)
            count += 1
    return count
