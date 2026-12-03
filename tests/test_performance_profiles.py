import os
import sqlite3
import sys
from dataclasses import replace
from types import SimpleNamespace

import pytest
from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QApplication, QInputDialog, QMessageBox

from gameunfold.graphics.simulation import NVIDIA
from gameunfold.library.compatibility import Compatibility
from gameunfold.runners.launch import build_launch, execute
from gameunfold.runners.profiles import Profile, resolve
from gameunfold.ui.app import Window


def available(name):
    return f"/bin/{name}"


@pytest.mark.parametrize(("mode", "kind", "expected"), [
    ("custom", "discrete", ("custom", True, False, None)),
    ("performance", "discrete", ("performance", True, False, None)),
    ("balanced", "discrete", ("balanced", False, True, 60)),
    ("powersave", "discrete", ("powersave", False, True, 30)),
    ("compatibility", "discrete", ("compatibility", False, False, None)),
    ("auto", "discrete", ("balanced", False, True, 60)),
    ("auto", "integrated", ("powersave", False, True, 30)),
    ("auto", "unknown", ("compatibility", False, False, None)),
])
def test_profile_policy(mode, kind, expected):
    game = SimpleNamespace(gamemode=True, mangohud=False)
    effective = resolve(Profile(mode), game, SimpleNamespace(kind=kind), available)
    assert (effective.mode, effective.gamemode, effective.mangohud, effective.fps) == expected
    assert not effective.show_hud


@pytest.mark.parametrize(("mode", "fps"), [
    ("invalid", None), ("balanced", 60), ("custom", 1), ("custom", 361),
    ("custom", True), ("custom", "60"),
])
def test_invalid_profile(mode, fps):
    with pytest.raises(ValueError):
        Profile(mode, fps)


def test_custom_hud_and_missing_tools():
    game = SimpleNamespace(gamemode=False, mangohud=True)
    effective = resolve(Profile("custom", 144), game, NVIDIA, available)
    assert effective.signature == "mangohud-fps:144:hud:1"
    with pytest.raises(ValueError, match="MangoHud"):
        resolve(Profile("balanced"), game, NVIDIA, lambda _: None)
    with pytest.raises(ValueError, match="GameMode"):
        resolve(Profile("performance"), game, NVIDIA, lambda _: None)


def test_old_sidecar_migrates_without_losing_observations(tmp_path):
    db = tmp_path / "compat.sqlite3"
    with sqlite3.connect(db) as conn:
        conn.executescript("""
        CREATE TABLE observations (
            id INTEGER PRIMARY KEY, game_key TEXT NOT NULL, runner TEXT NOT NULL,
            executable TEXT NOT NULL, gpu TEXT NOT NULL, arguments TEXT NOT NULL,
            gamemode INTEGER NOT NULL, mangohud INTEGER NOT NULL, outcome TEXT NOT NULL,
            exit_code INTEGER, started INTEGER NOT NULL, seconds INTEGER NOT NULL,
            verdict TEXT NOT NULL DEFAULT 'unconfirmed'
        );
        INSERT INTO observations VALUES
            (1,'a','/runner','/game.exe','gpu','[]',0,0,'exit_zero',0,1,5,'works');
        """)
    store = Compatibility(db)
    assert store.profile("a") == Profile()
    assert store.observations("a")[0]["verdict"] == "works"
    assert store.observations("a")[0]["profile"] == ""
    store.set_profile("a", Profile("custom", 90))
    assert Compatibility(db).profile("a") == Profile("custom", 90)
    assert store.profile("b") == Profile()
    store.record("a", "/runner", "/game.exe", "gpu", (), False, True,
                 "exit_zero", 0, 2, 5, "mangohud-fps:90:hud:0")
    assert store.observations("a")[0]["profile"] == "mangohud-fps:90:hud:0"


@pytest.fixture
def launch_inputs(tmp_path, monkeypatch):
    exe = tmp_path / "Game.exe"
    exe.write_bytes(b"MZ")
    runner = tmp_path / "runner"
    (runner / "files/bin").mkdir(parents=True)
    (runner / "files/bin/wine").touch()
    (runner / "proton").touch()
    (runner / "proton").chmod(0o700)
    for name in ("umu-run", "gamemoderun", "mangohud"):
        tool = tmp_path / name
        tool.write_text("#!/bin/sh\nexit 0\n")
        tool.chmod(0o700)
    monkeypatch.setattr("gameunfold.runners.launch.shutil.which", lambda name: str(tmp_path / name))
    return exe, runner, tmp_path / "prefixes"


def test_process_scoped_limit(launch_inputs, tmp_path, monkeypatch):
    monkeypatch.setenv("MANGOHUD_CONFIG", "fps_limit=240")
    monkeypatch.setenv("MANGOHUD_FPS_LIMIT", "120")
    monkeypatch.setenv("MANGOHUD_CONFIGFILE", "/old")
    plan = build_launch(*launch_inputs, (NVIDIA,), mangohud=True, fps_limit=60, show_hud=False)
    assert plan.environment["MANGOHUD_CONFIG"] == "fps_limit=60,no_display=1"
    assert "MANGOHUD_FPS_LIMIT" not in plan.environment
    assert "MANGOHUD_CONFIGFILE" not in plan.environment
    assert os.environ["MANGOHUD_CONFIG"] == "fps_limit=240"
    plan = replace(plan, command=(sys.executable, "-c",
                                 "import os; print(os.environ['MANGOHUD_CONFIG'])"))
    log = tmp_path / "log"
    assert execute(plan, tmp_path / "managed", log, lambda: False, lambda _: None) == 0
    assert "fps_limit=60,no_display=1" in log.read_text()
    manual = build_launch(*launch_inputs, (NVIDIA,))
    assert "MANGOHUD_CONFIG" not in manual.environment


def test_fps_rejected_without_mangohud_or_in_winetricks(launch_inputs, tmp_path):
    with pytest.raises(ValueError, match="limiter"):
        build_launch(*launch_inputs, (NVIDIA,), fps_limit=60)
    with pytest.raises(ValueError, match="limiter"):
        build_launch(*launch_inputs, (NVIDIA,), persistent_prefix=tmp_path / "game",
                     winetricks=("corefonts",), fps_limit=60)


def test_ui_profile_confirmation(tmp_path, monkeypatch):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "data"))
    monkeypatch.setattr("gameunfold.runners.profiles.shutil.which", available)
    app = QApplication.instance() or QApplication([])
    settings = QSettings(str(tmp_path / "settings.ini"), QSettings.Format.IniFormat)
    window = Window(settings, tmp_path / "library.sqlite3")
    page = window.library
    exe = tmp_path / "Game.exe"
    exe.write_bytes(b"MZ")
    page.library.save("Demo", exe, gamemode=True)
    monkeypatch.setattr(page, "gpu_options", lambda: (NVIDIA,))
    monkeypatch.setattr(QInputDialog, "getItem", lambda *args: (args[3][3], True))
    monkeypatch.setattr(QMessageBox, "question", lambda *args: QMessageBox.StandardButton.No)
    try:
        window.show_page("library")
        game = page.selected()
        page.profile_button.click()
        assert page.compatibility.profile(game.prefix_key) == Profile()
        monkeypatch.setattr(QMessageBox, "question", lambda *args: QMessageBox.StandardButton.Yes)
        page.profile_button.click()
        assert page.compatibility.profile(game.prefix_key) == Profile("balanced")
        assert page.library.list()[0] == game
        assert not window.launch.busy
    finally:
        window.close()
        app.processEvents()
