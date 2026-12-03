"""Upgrade actual installed historical and current wheels in a disposable home."""
import hashlib
import json
import os
import sqlite3
import sys
from contextlib import closing
from dataclasses import asdict
from importlib.metadata import version
from pathlib import Path

from PySide6.QtCore import QSettings

import gameunfold
from gameunfold.downloads.store import Store
from gameunfold.library.local import Library
from gameunfold.runners.prefix import Prefix
from gameunfold.storage.paths import Paths
from gameunfold.storage.save_backups import SaveBackups
from gameunfold.storage.save_locations import AutoPolicy, SaveLocations

mode = sys.argv[1]
root = Path(sys.argv[2]).resolve()
assert mode in {"seed", "verify"}
assert os.geteuid() != 0
assert Path(gameunfold.__file__).resolve().is_relative_to(Path(sys.prefix))
assert version("gameunfold") == ("0.0.29" if mode == "seed" else "0.0.30")
paths = Paths.discover()
assert all(p.is_relative_to(root) for p in (paths.data, paths.state, paths.config, paths.cache))
paths.prepare()
db = paths.data / "library.sqlite3"
library = Library(db)
settings = QSettings(str(paths.config / "settings.ini"), QSettings.Format.IniFormat)
store = Store(paths.state / "downloads")
backups = SaveBackups(paths.data / "save-backups")
locations = SaveLocations(db.with_suffix(".save-locations.sqlite3"), backups.root)
evidence = root / "evidence.json"


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def schema():
    with closing(sqlite3.connect(db)) as conn:
        assert conn.execute("PRAGMA integrity_check").fetchone() == ("ok",)
        return conn.execute("PRAGMA user_version").fetchone()[0]


if mode == "seed":
    assert not db.exists() and not evidence.exists()
    fixture = root / "fixture"
    fixture.mkdir()
    exe = fixture / "game.exe"
    exe.write_bytes(b"MZ synthetic data, never executed")
    runner = fixture / "proton"
    (runner / "files/bin").mkdir(parents=True)
    (runner / "proton").write_text("#!/bin/sh\nexit 1\n")
    (runner / "proton").chmod(0o700)
    (runner / "files/bin/wine").touch()
    custom = fixture / "prefixes"
    custom.mkdir()
    game_id = library.save("Upgrade fixture", exe, runner, True, True,
                           gpu="auto", arguments="--fixture")
    library.set_prefix_root(game_id, custom)
    game, = library.list()
    library.set_favorite(game.prefix_key, True)
    cover = fixture / "cover.png"
    cover.write_bytes(b"synthetic cover")
    library.set_cover(game.prefix_key, cover)
    library.record_session(game.prefix_key, 123, 1000, fixture / "launch.log")
    game, = library.list()
    prefix = Prefix(custom, game.prefix_key)
    prefix.prepare(exe, runner, fixture / "legacy")
    (prefix.path / "user.reg").write_bytes(b"original prefix")
    prefix_snapshot = prefix.backup()
    source = prefix.path / "saves"
    source.mkdir()
    (source / "slot").write_bytes(b"original save")
    locations.save(library, game, (), (source,))
    locations.set_policy(library, game, AutoPolicy(), AutoPolicy(True, True))
    snapshot = backups.create(game.prefix_key, source)
    (source / "slot").write_bytes(b"later save")
    parent = fixture / "downloads"
    parent.mkdir()
    record = store.create("magnet:?xt=urn:btih:" + "a" * 40, "magnet", parent, "Fixture")
    payload = Path(record.folder) / "payload"
    payload.write_bytes(b"partial payload")
    settings.setValue("language", "ru")
    settings.setValue("library/view", "list")
    settings.setValue("proton/default", str(runner))
    settings.sync()
    assert settings.status() == QSettings.Status.NoError
    files = [db, locations.path, store.path(record.key), payload, cover,
             prefix.path / "user.reg", prefix_snapshot / "prefix/user.reg",
             snapshot / "manifest.json", snapshot / "files/slot", source / "slot",
             paths.config / "settings.ini"]
    evidence.write_text(json.dumps({
        "game": asdict(game), "torrent": asdict(record), "schema": schema(),
        "files": {str(p): digest(p) for p in files},
        "snapshot": snapshot.name, "prefix_snapshot": str(prefix_snapshot),
        "source": str(source),
    }))
    print("PASS: historical 0.0.29 created real persistent fixture")
else:
    from gameunfold.library.environment import EnvironmentVariable, GameEnvironment
    from gameunfold.library.steam_records import SteamRecords
    from gameunfold.storage.save_restore import preview, restore

    saved = json.loads(evidence.read_text())
    game, = library.list()
    assert asdict(game) == saved["game"]
    assert schema() == saved["schema"] == 4
    records, errors = store.load()
    assert not errors and len(records) == 1 and asdict(records[0]) == saved["torrent"]
    assert settings.value("language") == "ru"
    assert settings.value("library/view") == "list"
    assert settings.value("proton/default") == game.runner
    prefix = Prefix(Path(game.prefix_root), game.prefix_key)
    assert prefix.last_runner() == game.runner
    assert Path(saved["prefix_snapshot"]) in prefix.snapshots()
    source = Path(saved["source"])
    assert locations.get(game.prefix_key) == (source,)
    assert locations.policy(game.prefix_key) == AutoPolicy(True, True)
    assert backups.verify(game.prefix_key, saved["snapshot"])["bytes"] == 13
    assert all(digest(Path(p)) == value for p, value in saved["files"].items())
    environment = GameEnvironment(db.with_suffix(".environment.sqlite3"))
    assert environment.get(game.prefix_key) == ()
    assert SteamRecords(db.with_suffix(".steam.sqlite3")).list() == ()
    entries = (EnvironmentVariable("DXVK_HUD", "fps"),)
    environment.save(library, game, (), entries)
    assert environment.get(game.prefix_key) == entries
    try:
        environment.save(library, game, (), ())
    except ValueError:
        pass
    else:
        raise AssertionError("Stale environment update accepted")
    assert environment.get(game.prefix_key) == entries
    plan = preview(backups, game.prefix_key, saved["snapshot"], (source,))
    result = restore(backups, plan, (source,))
    assert (source / "slot").read_bytes() == b"original save"
    assert (result.previous / "slot").read_bytes() == b"later save"
    assert (result.safety_backup / "files/slot").read_bytes() == b"later save"
    assert asdict(library.list()[0]) == saved["game"]
    print("PASS: 0.0.29 to 0.0.30 installed wheel upgrade and historical save restore")
