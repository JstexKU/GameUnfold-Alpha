"""Opt-in automatic save snapshots; no pruning or destructive operations."""
from dataclasses import dataclass

from gameunfold.storage.save_backups import check_cancel, manifest_entries, open_directory, scan
from gameunfold.storage.save_locations import validate_location


@dataclass(frozen=True)
class AutoResult:
    created: int
    unchanged: int


def backup_changed(backups, key, paths, cancelled):
    """Each approved location independently; earlier successful copies survive failure."""
    if not paths:
        raise ValueError("Configure save locations before enabling automatic backup")
    created = unchanged = 0
    # Only existing verified copies can suppress a new snapshot.
    rows = backups.history(key, cancelled).rows
    for path in paths:
        check_cancel(cancelled)
        source = validate_location(path, backups.root)
        with open_directory(source) as fd:
            entries, _ = scan(fd, cancelled, hashes=True)
        content = manifest_entries(entries)
        latest = next((row for row in rows if not row.error and row.source == str(source)), None)
        if latest is not None:
            try:
                previous = backups.verify(key, latest.name, cancelled)
            except InterruptedError:
                raise
            except (OSError, ValueError, RecursionError):
                previous = None
            if previous is not None and previous["entries"] == content:
                # Repeat read before skipping; directory may have changed while verifying.
                with open_directory(source) as fd:
                    checked, _ = scan(fd, cancelled, hashes=True)
                if manifest_entries(checked) == content:
                    unchanged += 1
                    continue
        backups.create(key, source, cancelled, kind="automatic")
        created += 1
    return AutoResult(created, unchanged)
