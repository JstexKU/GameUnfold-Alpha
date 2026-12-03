"""Explicit executable-root relocation in a verified private backup, never the active profile."""
import argparse
import hashlib
import json
import re
import sqlite3
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path

from gameunfold.library.local import validate_exe
from gameunfold.storage import profile_backup as backup

MAX_GAMES = 2000


@dataclass(frozen=True)
class PathReview:
    game_key: str
    title: str
    field: str
    previous: str
    proposed: str
    status: str


@dataclass(frozen=True)
class Review:
    manifest_sha256: str
    old_root: Path
    new_root: Path
    rows: tuple[PathReview, ...]


def path_value(value):
    if not isinstance(value, str) or not value or len(value) > 4096:
        return None
    if any(ord(char) < 32 or ord(char) == 127 for char in value):
        return None
    path = Path(value)
    return path if path.is_absolute() and ".." not in path.parts else None


def roots(old, new):
    old = path_value(str(old))
    new = path_value(str(new))
    if old is None or new is None or old == Path("/") or new == Path("/"):
        raise ValueError("Select absolute non-root directories")
    new = new.resolve(strict=True)
    if not new.is_dir() or old == new:
        raise ValueError("Select a different existing destination root")
    return old, new


def present(path, directory=False):
    try:
        return path is not None and (path.is_dir() if directory else path.is_file())
    except (OSError, RuntimeError):
        return False


def executable_target(path, old, new):
    if path is None:
        return "", "INVALID_PATH"
    if not path.is_relative_to(old):
        return str(path), "UNCHANGED_PRESENT" if present(path) else "UNCHANGED_MISSING"
    candidate = new / path.relative_to(old)
    try:
        resolved = candidate.resolve(strict=True)
        if not resolved.is_relative_to(new):
            return str(candidate), "OUTSIDE_ROOT"
        return str(validate_exe(resolved)), "REMAP"
    except FileNotFoundError:
        return str(candidate), "TARGET_MISSING"
    except (OSError, ValueError, RuntimeError):
        return str(candidate), "TARGET_INVALID"


def inspect(source, old, new):
    source = Path(source)
    old, new = roots(old, new)
    backup.verify(source)
    pin = hashlib.sha256((source / backup.MANIFEST).read_bytes()).hexdigest()
    rows = []
    destinations = {}
    with closing(backup.connect_readonly(source / backup.REQUIRED)) as conn:
        records = conn.execute(
            "SELECT prefix_key,title,executable,runner,prefix_root,cover,last_log "
            "FROM games ORDER BY id LIMIT ?", (MAX_GAMES + 1,),
        ).fetchall()
    if len(records) > MAX_GAMES:
        raise ValueError("Library exceeds relocation review limit")
    for key, title, executable, runner, prefix, cover, log in records:
        if not isinstance(key, str) or not re.fullmatch(r"[a-f0-9]{32}", key):
            raise ValueError("Invalid game identity")
        path = path_value(executable)
        target, status = executable_target(path, old, new)
        rows.append(PathReview(key, title, "executable", executable or "", target, status))
        effective = target if status == "REMAP" else executable
        effective_path = path_value(effective)
        if effective_path is not None:
            canonical = str(effective_path.resolve())
            destinations.setdefault(canonical, []).append(key)
        for field, value, directory in (
            ("runner", runner, True), ("prefix_root", prefix, True),
            ("cover", cover, False), ("last_log", log, False),
        ):
            if value:
                status = "REVIEW_PRESENT" if present(path_value(value), directory) else "REVIEW_MISSING"
                rows.append(PathReview(key, title, field, value, value, status))
    conflicts = {key for keys in destinations.values() if len(keys) > 1 for key in keys}
    rows = [PathReview(r.game_key, r.title, r.field, r.previous, r.proposed, "CONFLICT")
            if r.field == "executable" and r.game_key in conflicts else r for r in rows]
    return Review(pin, old, new, tuple(rows))


def relocate(source, destination, review, protected=()):
    if any(r.status == "CONFLICT" for r in review.rows):
        raise ValueError("Conflicting executable destinations")
    changes = [r for r in review.rows if r.status == "REMAP"]
    if not changes:
        raise ValueError("No valid executable paths to remap")

    def transform(stage):
        if inspect(stage, review.old_root, review.new_root) != review:
            raise ValueError("Backup or destination paths changed; review again")
        with closing(sqlite3.connect(stage / backup.REQUIRED)) as conn, conn:
            conn.execute("PRAGMA trusted_schema=OFF")
            conn.execute("BEGIN IMMEDIATE")
            for row in changes:
                cursor = conn.execute(
                    "UPDATE games SET executable=? WHERE prefix_key=? AND executable IS ?",
                    (row.proposed, row.game_key, row.previous),
                )
                if cursor.rowcount != 1:
                    raise ValueError("Game changed; review again")
        # Preserve the remaining private files byte-for-byte; only the library digest changes.
        record = backup.manifest(stage)
        for index, row in enumerate(record["files"]):
            if row["name"] == backup.REQUIRED:
                record["files"][index] = backup.entry(stage / backup.REQUIRED, backup.REQUIRED)
        (stage / backup.MANIFEST).write_text(json.dumps(record, indent=2, sort_keys=True) + "\n")

    backup.recover(source, destination, protected, transform=transform)
    return len(changes)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("old_root", type=Path)
    parser.add_argument("new_root", type=Path)
    args = parser.parse_args(argv)
    try:
        review = inspect(args.source, args.old_root, args.new_root)
        counts = {}
        for row in review.rows:
            counts[row.status] = counts.get(row.status, 0) + 1
        print(json.dumps(counts, sort_keys=True))
    except (OSError, ValueError, RuntimeError, sqlite3.Error, TypeError, KeyError) as error:
        parser.exit(1, f"Relocation refused ({type(error).__name__}). Review paths again.\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
