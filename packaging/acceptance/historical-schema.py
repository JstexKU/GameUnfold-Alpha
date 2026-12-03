"""Migrate databases created by the actual historical schema initializers."""
import re
import runpy
import shutil
import sqlite3
import sys
from contextlib import closing
from dataclasses import asdict
from pathlib import Path

from gameunfold.library.local import Library
from gameunfold.storage.database import SCHEMA_VERSION, initialize

root = Path(sys.argv[1]).resolve()
assert root.is_dir()
assert SCHEMA_VERSION == 4


def state(db):
    with closing(sqlite3.connect(db)) as conn:
        assert conn.execute("PRAGMA integrity_check").fetchone() == ("ok",)
        return (
            conn.execute("PRAGMA user_version").fetchone()[0],
            conn.execute("PRAGMA table_info(games)").fetchall(),
            conn.execute("SELECT * FROM games ORDER BY id").fetchall(),
            conn.execute("SELECT name,sql FROM sqlite_master ORDER BY name").fetchall(),
        )


def seed(old_version, db):
    # Load the exact committed historical implementation, not a re-created schema.
    old = runpy.run_path(str(root / f"schema-{old_version}.py"))
    old["initialize"](db)
    assert state(db)[0] == old_version
    records = []
    with closing(sqlite3.connect(db)) as conn, conn:
        for ident in (7, 19):
            exe = root / f"game-{ident}.exe"
            exe.write_bytes(b"MZ historical migration fixture")
            fields = {
                "id": ident, "title": f"Historical game {ident}", "executable": str(exe),
            }
            if old_version >= 2:
                fields.update(runner=str(root / "runner"), gamemode=1, mangohud=ident == 7)
            if old_version >= 3:
                fields.update(prefix_key=f"{ident:032x}", prefix_root=str(root / "prefixes"))
            columns = ",".join(fields)
            marks = ",".join("?" for _ in fields)
            conn.execute(f"INSERT INTO games ({columns}) VALUES ({marks})", tuple(fields.values()))
            records.append(fields)
    return records


def verify(db, records):
    games = sorted(Library(db).list(), key=lambda game: game.id)
    assert len(games) == len(records)
    for game, old in zip(games, records, strict=True):
        row = asdict(game)
        assert all(row[key] == value for key, value in old.items())
        assert re.fullmatch("[a-f0-9]{32}", game.prefix_key)
        assert game.cover is None and not game.favorite
        assert game.gpu is None and game.arguments == ""
        assert game.play_seconds == 0 and game.last_played is None and game.last_log is None
        if "prefix_key" not in old:
            assert game.prefix_root is None
        if "runner" not in old:
            assert game.runner is None and not game.gamemode and not game.mangohud
        assert Path(game.executable).read_bytes() == b"MZ historical migration fixture"
    assert len({game.prefix_key for game in games}) == len(games)
    assert state(db)[0] == 4
    before = db.read_bytes()
    assert sorted(Library(db).list(), key=lambda game: game.id) == games
    assert db.read_bytes() == before
    return games


for old_version in (1, 2, 3):
    db = root / f"library-v{old_version}.sqlite3"
    records = seed(old_version, db)
    # Preserve a real SQLite backup before migration; verify it remains usable.
    backup = root / f"backup-v{old_version}.sqlite3"
    with closing(sqlite3.connect(db)) as source, closing(sqlite3.connect(backup)) as target:
        source.backup(target)
    original = backup.read_bytes()
    assert state(backup) == state(db)
    verify(db, records)
    assert backup.read_bytes() == original and state(backup)[0] == old_version
    if old_version == 2:
        recovery = root / "recovered-v2.sqlite3"
        shutil.copyfile(backup, recovery)
        verify(recovery, records)
        assert backup.read_bytes() == original
    print(f"PASS: historical SQLite schema {old_version} -> 4, stable records and backup")

# Deliberately inconsistent v2: fail late, after v2->v3 has added columns,
# assigned identities and created an index. The entire transaction must roll back.
broken = root / "interrupted.sqlite3"
seed(2, broken)
with closing(sqlite3.connect(broken)) as conn, conn:
    conn.execute("ALTER TABLE games ADD COLUMN cover TEXT")
original = broken.read_bytes()
before = state(broken)
try:
    initialize(broken)
except sqlite3.OperationalError as error:
    assert "duplicate column name: cover" in str(error)
else:
    raise AssertionError("Inconsistent historical schema was silently accepted")
assert state(broken) == before and broken.read_bytes() == original
assert not broken.with_name(broken.name + "-journal").exists()
print("PASS: failed multi-step migration rolls back all changes")

# Future versions must never be opened by destructive reinitialization.
future = root / "future.sqlite3"
shutil.copyfile(root / "library-v3.sqlite3", future)
with closing(sqlite3.connect(future)) as conn, conn:
    conn.execute("PRAGMA user_version = 5")
original = future.read_bytes()
try:
    initialize(future)
except RuntimeError as error:
    assert "newer than this application" in str(error)
else:
    raise AssertionError("Future schema accepted")
assert future.read_bytes() == original and state(future)[0] == 5
print("PASS: historical schema migration and recovery acceptance")
