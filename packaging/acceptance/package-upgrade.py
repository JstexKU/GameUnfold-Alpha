"""Check existing Steam and environment data across distinct installed packages."""
import hashlib
import json
import os
import sys
from dataclasses import asdict
from importlib.metadata import version
from pathlib import Path

from PySide6.QtCore import QSettings

import gameunfold
from gameunfold.library.environment import EnvironmentVariable, GameEnvironment, launch_environment
from gameunfold.library.local import Library
from gameunfold.library.steam import scan_steam
from gameunfold.library.steam_records import SteamRecords
from gameunfold.storage.paths import Paths

mode = sys.argv[1]
assert mode in {"seed", "verify"}
assert os.geteuid() != 0
site = Path("/opt/gameunfold/python")
assert Path(gameunfold.__file__).resolve().is_relative_to(site)
assert version("gameunfold") == "0.0.30"
runtime = site / "gameunfold/runners/runtime.py"
assert runtime.is_file() == (mode == "verify")
if mode == "verify":
    assert hashlib.sha256(runtime.read_bytes()).hexdigest() == sys.argv[2]
root = Path.home() / "upgrade-fixture"
paths = Paths.discover()
assert all(p.is_relative_to(root) for p in (paths.config, paths.data, paths.cache, paths.state))
paths.prepare()
db = paths.data / "library.sqlite3"
library = Library(db)
env = GameEnvironment(db.with_suffix(".environment.sqlite3"))
steam = SteamRecords(db.with_suffix(".steam.sqlite3"))
settings_path = paths.config / "settings.ini"
settings = QSettings(str(settings_path), QSettings.Format.IniFormat)
evidence = root / "evidence.json"
manifest = root / "steam/steamapps/appmanifest_100.acf"
entries = (EnvironmentVariable("DXVK_HUD", "fps"),
           EnvironmentVariable("PROTON_NO_FSYNC", "1", False))


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


if mode == "seed":
    assert not evidence.exists() and not db.exists()
    exe = root / "fixture.exe"
    exe.write_bytes(b"MZ synthetic fixture, never executed")
    library.save("Fixture", exe, gamemode=True, arguments="--test")
    game, = library.list()
    env.save(library, game, (), entries)
    (manifest.parent / "common/Demo").mkdir(parents=True)
    manifest.write_text(
        '"AppState" { "appid" "100" "name" "Demo" "installdir" "Demo" "StateFlags" "4" }'
    )
    reference, = scan_steam((root / "steam",)).games
    assert steam.add(reference)
    settings.setValue("language", "ru")
    settings.setValue("library/view", "list")
    settings.sync()
    assert settings.status() == QSettings.Status.NoError
    evidence.write_text(json.dumps({
        "game": asdict(game),
        "steam": [reference.app_id, reference.name, str(reference.directory), str(reference.library)],
        "files": {str(p): digest(p) for p in (db, env.path, steam.path, settings_path, manifest, exe)},
    }))
    print("PASS: old installed package populated Steam and environment stores")
else:
    saved = json.loads(evidence.read_text())
    game, = library.list()
    assert asdict(game) == saved["game"]
    assert env.get(game.prefix_key) == entries
    assert launch_environment(entries) == {"DXVK_HUD": "fps"}
    reference, = steam.list()
    assert [reference.app_id, reference.name,
            str(reference.directory), str(reference.library)] == saved["steam"]
    assert scan_steam((root / "steam",)).games[0] == reference
    assert not (reference.library / "steamapps/compatdata").exists()
    assert settings.value("language") == "ru"
    assert settings.value("library/view") == "list"
    assert all(digest(Path(p)) == value for p, value in saved["files"].items())
    # Confirm the new installed app can update the preserved data, rather than
    # merely leaving unreadable databases behind.
    changed = (EnvironmentVariable("DXVK_HUD", "full"),)
    env.save(library, game, entries, changed)
    assert env.get(game.prefix_key) == changed
    assert not steam.add(reference)
    assert steam.list() == (reference,)
    assert digest(manifest) == saved["files"][str(manifest)]
    print("PASS: distinct package upgrade preserved Steam and environment data")
