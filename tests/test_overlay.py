import os
import subprocess
import sys
from dataclasses import replace
from types import SimpleNamespace

import pytest
from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QApplication, QCheckBox, QDialog

from gameunfold.graphics.simulation import NVIDIA
from gameunfold.library.compatibility import Compatibility
from gameunfold.runners.launch import build_launch, execute
from gameunfold.runners.overlay import Overlay, configuration, tool_status
from gameunfold.ui.app import Window


@pytest.mark.parametrize("values", [
    {"position": "bad"}, {"font_size": 11}, {"font_size": 49},
    {"metrics": ("exec",)}, {"metrics": ("fps", "fps")}, {"record": True},
])
def test_invalid_overlay(values):
    with pytest.raises(ValueError):
        Overlay(**values)


def test_configuration_and_recording(tmp_path):
    overlay = Overlay(True, "bottom-right", 32, ("fps", "gpu_temp"), True)
    options = dict(part.split("=", 1) for part in
                   configuration(overlay, 60, True, tmp_path).split(","))
    assert options["fps"] == "1" and options["gpu_temp"] == "1"
    assert options["cpu_stats"] == "0" and options["fps_limit"] == "60"
    assert options["output_folder"] == str(tmp_path)
    assert options["autostart_log"] == "1" and options["log_duration"] == "120"
    assert options["log_interval"] == "100"
    assert options["permit_upload"] == options["upload_logs"] == "0"


@pytest.mark.parametrize("path", ["relative", "/tmp/a,b", "/tmp/a:b", "/tmp/a\nb"])
def test_reject_ambiguous_output(path):
    with pytest.raises(ValueError, match="unsupported"):
        configuration(Overlay(enabled=True, record=True), None, True, path)


def test_recording_requires_visible_overlay(tmp_path):
    with pytest.raises(ValueError, match="visible"):
        configuration(Overlay(enabled=True, record=True), 30, False, tmp_path)
    with pytest.raises(ValueError, match="required"):
        configuration(Overlay(enabled=True, record=True), None, True)


def test_store_and_signature(tmp_path):
    store = Compatibility(tmp_path / "compat.sqlite3")
    overlay = Overlay(True, "top-right", 32, ("fps",), True)
    assert store.overlay("a") == Overlay()
    store.set_overlay("a", overlay)
    assert Compatibility(store.path).overlay("a") == overlay
    assert store.overlay("b") == Overlay()
    effective = SimpleNamespace(signature="base", mangohud=True, show_hud=True)
    assert Overlay().signature(effective) == "base|overlay:basic-v1"
    effective.show_hud = False
    assert Overlay().signature(effective) == "base"
    effective.show_hud = True
    assert overlay.signature(effective) != replace(overlay, record=False).signature(effective)
    effective.mangohud = False
    assert overlay.signature(effective) == "base"


def test_tool_status_read_only():
    calls = []

    def run(args, **kwargs):
        calls.append(args)
        assert kwargs["timeout"] == 3
        return subprocess.CompletedProcess(args, 0, "active", "")

    result = tool_status(lambda name: "/bin/" + name, run)
    assert calls == [["/bin/gamemoded", "-s"]]
    assert result["status"] == "queried" and result["detail"] == "active"
    assert tool_status(lambda _: None)["status"] == "unavailable"


def test_tool_timeout():
    def run(args, **_kwargs):
        raise subprocess.TimeoutExpired(args, 3)

    assert tool_status(lambda name: "/bin/" + name, run)["status"] == "query_failed"


def test_child_environment_and_exclusions(tmp_path, monkeypatch):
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
    monkeypatch.setenv("MANGOHUD_CONFIGFILE", "/old")
    monkeypatch.setenv("MANGOHUD_CONFIG", "fps_limit=240")
    args = (exe, runner, tmp_path / "prefixes", (NVIDIA,))
    overlay = Overlay(enabled=True, record=True)
    folder = tmp_path / "record"
    plan = build_launch(*args, mangohud=True, fps_limit=60, overlay=overlay,
                        overlay_output=folder)
    assert not folder.exists()
    assert "MANGOHUD_CONFIGFILE" not in plan.environment
    assert os.environ["MANGOHUD_CONFIG"] == "fps_limit=240"
    plan = replace(plan, command=(sys.executable, "-c",
                                 "import os; print(os.environ['MANGOHUD_CONFIG'])"))
    log = tmp_path / "log"
    assert execute(plan, tmp_path / "managed", log, lambda: False, lambda _: None,
                   prepare=lambda: folder.mkdir(mode=0o700)) == 0
    assert f"output_folder={folder}" in log.read_text()
    assert "fps_limit=60" in log.read_text()
    with pytest.raises(ValueError, match="requires"):
        build_launch(*args, overlay=overlay, overlay_output=folder)
    with pytest.raises(ValueError, match="requires"):
        build_launch(*args, persistent_prefix=tmp_path / "game",
                     winetricks=("corefonts",), overlay=overlay)


def test_ui_overlay_save_cancel(tmp_path, monkeypatch):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "data"))
    app = QApplication.instance() or QApplication([])
    window = Window(QSettings(str(tmp_path / "settings.ini"), QSettings.Format.IniFormat),
                    tmp_path / "library.sqlite3")
    page = window.library
    exe = tmp_path / "Game.exe"
    exe.write_bytes(b"MZ")
    page.library.save("Demo", exe)
    try:
        window.show_page("library")
        game = page.selected()
        monkeypatch.setattr(QDialog, "exec", lambda _: QDialog.DialogCode.Rejected)
        page.overlay_button.click()
        assert page.compatibility.overlay(game.prefix_key) == Overlay()

        def accept(dialog):
            for check in dialog.findChildren(QCheckBox):
                if check.text() == "Custom settings":
                    check.setChecked(True)
            return QDialog.DialogCode.Accepted

        page.set_language(False)
        monkeypatch.setattr(QDialog, "exec", accept)
        page.overlay_button.click()
        assert page.compatibility.overlay(game.prefix_key).enabled
        assert page.library.list()[0] == game
        assert not window.launch.busy
    finally:
        window.close()
        app.processEvents()


@pytest.mark.parametrize("cap", [None, 60])
def test_visible_basic_overlay_uses_explicit_metrics(tmp_path, monkeypatch, cap):
    exe = tmp_path / "Game.exe"
    exe.write_bytes(b"MZ")
    runner = tmp_path / "runner"
    (runner / "files/bin").mkdir(parents=True)
    (runner / "files/bin/wine").touch()
    (runner / "proton").touch()
    (runner / "proton").chmod(0o700)
    for name in ("umu-run", "mangohud"):
        tool = tmp_path / name
        tool.write_text("#!/bin/sh\nexit 0\n")
        tool.chmod(0o700)
    monkeypatch.setattr("gameunfold.runners.launch.shutil.which", lambda name: str(tmp_path / name))
    monkeypatch.setenv("MANGOHUD_CONFIG", "preset=0")
    monkeypatch.setenv("MANGOHUD_CONFIGFILE", "/old")
    args = (exe, runner, tmp_path / "prefixes", (NVIDIA,))
    plan = build_launch(*args, mangohud=True, fps_limit=cap, overlay=Overlay())
    options = dict(part.split("=", 1) for part in plan.environment["MANGOHUD_CONFIG"].split(","))
    assert options["fps"] == options["frametime"] == options["cpu_stats"] == "1"
    assert options["gpu_stats"] == options["ram"] == options["vram"] == "1"
    assert options["no_display"] == options["permit_upload"] == options["upload_logs"] == "0"
    assert "read_cfg" not in options and "preset" not in options
    assert "MANGOHUD_CONFIGFILE" not in plan.environment
    assert options.get("fps_limit") == (str(cap) if cap else None)
    assert os.environ["MANGOHUD_CONFIG"] == "preset=0"
    custom = build_launch(*args, mangohud=True, overlay=Overlay(enabled=True, metrics=("fps",)))
    assert "gpu_stats=0" in custom.environment["MANGOHUD_CONFIG"]
    disabled = build_launch(*args)
    assert "MANGOHUD_CONFIG" not in disabled.environment
