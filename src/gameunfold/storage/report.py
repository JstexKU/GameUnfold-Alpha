"""Read-only collection of storage inventory sources."""
import sqlite3
from contextlib import closing
from dataclasses import dataclass, field
from pathlib import Path
from types import SimpleNamespace

from gameunfold.downloads.store import Store
from gameunfold.runners.proton import discover
from gameunfold.storage.cleanup_review import Review, review
from gameunfold.storage.inventory import Inventory, application_targets, inventory
from gameunfold.storage.save_backups import check_cancel


@dataclass(frozen=True)
class StorageReport:
    inventory: Inventory
    warnings: tuple[str, ...] = ()
    cleanup: Review = field(default_factory=Review)


def collect(paths, database, runner_root, custom, download_root, cancelled=lambda: False, *, preferred=""):
    warnings = []
    games = []
    library_complete = downloads_complete = True
    check_cancel(cancelled)
    database = Path(database)
    if database.exists():
        try:
            with closing(sqlite3.connect(
                database.resolve().as_uri() + "?mode=ro", uri=True, timeout=1,
            )) as conn:
                for row in conn.execute(
                    "SELECT title,executable,prefix_key,prefix_root,runner FROM games ORDER BY id LIMIT 513"
                ):
                    check_cancel(cancelled)
                    games.append(SimpleNamespace(title=row[0], executable=row[1],
                                                 prefix_key=row[2], prefix_root=row[3], runner=row[4]))
            if len(games) > 512:
                library_complete = False
                warnings.append("Library source exceeds target limit")
                games = games[:512]
        except (OSError, sqlite3.Error):
            library_complete = False
            warnings.append("Library source unavailable")
    else:
        library_complete = False
    check_cancel(cancelled)
    try:
        runners = discover(runner_root, custom)
    except (OSError, ValueError, RuntimeError):
        runners = []
        warnings.append("Proton source unavailable")
    check_cancel(cancelled)
    try:
        downloads, errors = Store(download_root).load()
        if errors:
            downloads_complete = False
            warnings.append("Some download records could not be read")
    except (OSError, ValueError, RuntimeError):
        downloads = []
        downloads_complete = False
        warnings.append("Download source unavailable")
    check_cancel(cancelled)
    targets = application_targets(paths, games, runners, downloads)
    result = inventory(targets, cancelled)
    cleanup = review(
        paths, runner_root, runners, games, downloads, download_root, preferred, cancelled,
        library_complete=library_complete, downloads_complete=downloads_complete,
    )
    return StorageReport(result, tuple(warnings), cleanup)
