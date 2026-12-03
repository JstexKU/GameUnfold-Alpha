import time
from pathlib import Path
from types import SimpleNamespace

import pytest
from PySide6.QtCore import QSettings
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QInputDialog, QMessageBox

from gameunfold.runners.dependencies import (
    VERBS,
    game_review,
    prepare_dependencies,
    recorded_verbs,
    review,
)
from gameunfold.runners.diagnose import analyze
from gameunfold.runners.prefix import Prefix
from gameunfold.ui.app import Window


@pytest.mark.parametrize(("dll", "verb"), [
    ("msvcr80.dll", "vcrun2005"),
    ("msvcp90.dll", "vcrun2008"),
    ("msvcr100.dll", "vcrun2010"),
    ("msvcp110.dll", "vcrun2012"),
    ("msvcr120.dll", "vcrun2013"),
    ("vcruntime140_1.dll", "vcrun2022"),
    ("d3dx9_43.dll", "d3dx9"),
    ("d3dx10_43.dll", "d3dx10"),
    ("d3dx11_43.dll", "d3dx11_43"),
    ("d3dcompiler_43.dll", "d3dcompiler_43"),
    ("d3dcompiler_47.dll", "d3dcompiler_47"),
    ("xinput1_3.dll", "xinput"),
])
def test_missing_dll_mapping(dll, verb):
    result = review(analyze(f"err:module:import_dll Library {dll} not found", exit_code=1))
    assert len(result.proposals) == 1
    assert result.proposals[0].verb == verb in VERBS
    assert result.proposals[0].evidence == (dll,)


def test_dotnet_unknown_and_system_errors_do_not_guess():
    text = (
        "err:module:import_dll Library hostfxr.dll not found\n"
        "err:module:import_dll Library example.dll not found\n"
        "VK_ERROR_INCOMPATIBLE_DRIVER\nNo space left on device"
    )
    result = review(analyze(text, exit_code=1))
    assert not result.proposals and result.dotnet
    assert result.unresolved == ("example.dll", "hostfxr.dll")
    assert result.blockers == ("disk",)


def test_dedup_and_history(tmp_path):
    path = tmp_path / "winetricks.log"
    path.write_text("vcrun2022\narbitrary-command\ncorefonts\n")
    history, limited = recorded_verbs(tmp_path)
    assert history == {"vcrun2022", "corefonts"} and not limited
    text = "\n".join(
        f"err:module:import_dll Library {dll} not found"
        for dll in ("msvcp140.dll", "vcruntime140.dll")
    )
    result = review(analyze(text, exit_code=1), history)
    assert len(result.proposals) == 1 and result.proposals[0].recorded
    assert result.proposals[0].evidence == ("msvcp140.dll", "vcruntime140.dll")


def test_history_symlink_rejected(tmp_path):
    outside = tmp_path / "outside"
    outside.write_text("vcrun2022")
    (tmp_path / "winetricks.log").symlink_to(outside)
    assert recorded_verbs(tmp_path) == (frozenset(), True)



def test_history_umu_self_alias(tmp_path):
    (tmp_path / "pfx").symlink_to(".", target_is_directory=True)
    assert recorded_verbs(tmp_path) == (frozenset(), False)
    (tmp_path / "winetricks.log").write_text("corefonts\n")
    assert recorded_verbs(tmp_path) == (frozenset({"corefonts"}), False)


def test_history_external_pfx_link_rejected(tmp_path):
    prefix = tmp_path / "prefix"
    prefix.mkdir()
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "winetricks.log").write_text("vcrun2022\n")
    (prefix / "winetricks.log").write_text("corefonts\n")
    (prefix / "pfx").symlink_to(outside, target_is_directory=True)
    assert recorded_verbs(prefix) == (frozenset({"corefonts"}), True)


def test_history_real_nested_pfx(tmp_path):
    nested = tmp_path / "pfx"
    nested.mkdir()
    (nested / "winetricks.log").write_text("corefonts\n")
    assert recorded_verbs(tmp_path) == (frozenset({"corefonts"}), False)


def test_history_prefix_root_link_rejected(tmp_path):
    outside = tmp_path / "outside"
    (outside / "pfx").mkdir(parents=True)
    (outside / "pfx/winetricks.log").write_text("corefonts\n")
    link = tmp_path / "prefix"
    link.symlink_to(outside, target_is_directory=True)
    assert recorded_verbs(link) == (frozenset(), True)


def test_managed_game_log_and_detailed_log(tmp_path):
    logs = tmp_path / "logs"
    logs.mkdir()
    log = logs / "game.log"
    log.write_text("UMU exit code: 1\n")
    debug = log.with_suffix(".proton")
    debug.mkdir()
    (debug / "steam-1.log").write_text(
        "err:module:import_dll Library msvcr120.dll not found\n"
    )
    game = SimpleNamespace(last_log=str(log))
    result = game_review(game, tmp_path / "prefix", logs)
    assert result.outcome == "failure" and result.proposals[0].verb == "vcrun2013"
    outside = tmp_path / "outside.log"
    outside.write_text("UMU exit code: 1")
    with pytest.raises(ValueError, match="outside"):
        game_review(SimpleNamespace(last_log=str(outside)), tmp_path, logs)


def test_backup_before_dependency_change(tmp_path):
    runner = tmp_path / "runner"
    runner.mkdir()
    manager = Prefix(tmp_path / "games", "a" * 32)
    exe = tmp_path / "Game.exe"
    exe.write_bytes(b"MZ")
    manager.prepare(exe, runner, tmp_path / "legacy")
    marker = manager.path / "user.reg"
    marker.write_text("before")
    snapshot = prepare_dependencies(manager, runner, ("vcrun2022",))
    marker.write_text("after")
    assert (snapshot / "prefix/user.reg").read_text() == "before"
    assert manager.last_runner() == str(runner)
    assert len(manager.snapshots()) == 1



def test_corefonts_preserves_shared_proton_files_and_snapshot(tmp_path):
    runner = tmp_path / "runner"
    shared = runner / "files/share/fonts"
    shared.mkdir(parents=True)
    original = shared / "arial.ttf"
    original.write_bytes(b"shared font")
    manager = Prefix(tmp_path / "games", "a" * 32)
    manager.prepare(tmp_path / "Game.exe", runner, tmp_path / "legacy")
    (manager.path / "pfx").symlink_to(".", target_is_directory=True)
    fonts = manager.path / "drive_c/windows/Fonts"
    fonts.mkdir(parents=True)
    live = fonts / "arial.ttf"
    live.symlink_to(original)
    unrelated = fonts / "other.ttf"
    unrelated.symlink_to(original)
    snapshot = prepare_dependencies(manager, runner, ("corefonts",))
    old = snapshot / "prefix/drive_c/windows/Fonts/arial.ttf"
    assert old.is_symlink() and old.read_bytes() == b"shared font"
    assert not live.is_symlink() and live.read_bytes() == b"shared font"
    live.write_bytes(b"new font")
    assert original.read_bytes() == old.read_bytes() == b"shared font"
    assert unrelated.is_symlink()


def test_corefonts_refuses_external_target_before_backup(tmp_path):
    runner = tmp_path / "runner"
    runner.mkdir()
    external = tmp_path / "external.ttf"
    external.write_bytes(b"external")
    manager = Prefix(tmp_path / "games", "b" * 32)
    manager.prepare(tmp_path / "Game.exe", runner, tmp_path / "legacy")
    fonts = manager.path / "drive_c/windows/Fonts"
    fonts.mkdir(parents=True)
    live = fonts / "arial.ttf"
    live.symlink_to(external)
    with pytest.raises(ValueError, match="Unsafe corefonts link"):
        prepare_dependencies(manager, runner, ("corefonts",))
    assert live.is_symlink() and external.read_bytes() == b"external"
    assert not manager.snapshots()


def test_corefonts_does_not_follow_linked_font_directory(tmp_path):
    runner = tmp_path / "runner"
    runner.mkdir()
    manager = Prefix(tmp_path / "games", "c" * 32)
    manager.prepare(tmp_path / "Game.exe", runner, tmp_path / "legacy")
    windows = manager.path / "drive_c/windows"
    windows.mkdir(parents=True)
    (windows / "Fonts").symlink_to(tmp_path, target_is_directory=True)
    with pytest.raises(ValueError, match="Invalid managed directory"):
        prepare_dependencies(manager, runner, ("corefonts",))
    assert not manager.snapshots()


def test_no_implicit_runner_change_or_prefix_creation(tmp_path):
    runner = tmp_path / "runner"
    runner.mkdir()
    other = tmp_path / "other"
    other.mkdir()
    manager = Prefix(tmp_path / "games", "b" * 32)
    with pytest.raises(ValueError, match="Initialize"):
        prepare_dependencies(manager, runner, ("vcrun2022",))
    assert not manager.directory.exists()
    manager.prepare(tmp_path / "Game.exe", runner, tmp_path / "legacy")
    with pytest.raises(ValueError, match="selected Proton"):
        prepare_dependencies(manager, other, ("vcrun2022",))
    assert not manager.snapshots()
    assert manager.last_runner() == str(runner)


@pytest.mark.parametrize("verbs", [(), ("bad",), ("corefonts", "corefonts")])
def test_reject_unapproved_verbs(tmp_path, verbs):
    with pytest.raises(ValueError, match="Unsupported"):
        prepare_dependencies(Prefix(tmp_path, "a" * 32), Path("/runner"), verbs)


def test_ui_review_selects_component_not_automatic_launch(tmp_path, monkeypatch):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "data"))
    app = QApplication.instance() or QApplication([])
    settings = QSettings(str(tmp_path / "settings.ini"), QSettings.Format.IniFormat)
    window = Window(settings, tmp_path / "library.sqlite3")
    page = window.prefixes
    runner = tmp_path / "runner"
    (runner / "files/bin").mkdir(parents=True)
    (runner / "files/bin/wine").touch()
    (runner / "proton").touch()
    (runner / "proton").chmod(0o700)
    exe = tmp_path / "Game.exe"
    exe.write_bytes(b"MZ")
    page.library.save("Demo", exe, runner)
    game, = page.library.list()
    manager = page.manager(game)
    manager.prepare(exe, runner, tmp_path / "legacy")
    log = window.launch.paths.state / "logs" / "game.log"
    log.parent.mkdir(parents=True, exist_ok=True)
    log.write_text("err:module:import_dll Library msvcr120.dll not found\nUMU exit code: 1")
    page.library.record_session(game.prefix_key, 1, 100, log)
    calls = []
    page.play = lambda *args: calls.append(args)
    monkeypatch.setattr(QInputDialog, "getItem", lambda *args: (args[3][0], False))
    monkeypatch.setattr(QMessageBox, "information", lambda *args: None)
    try:
        window.show_page("prefixes")
        assert page.dependencies_button.isEnabled()
        page.dependencies_button.click()
        deadline = time.monotonic() + 15
        while page.busy and time.monotonic() < deadline:
            QTest.qWait(20)
        assert not page.busy and not calls
        monkeypatch.setattr(QInputDialog, "getItem", lambda *args: (args[3][0], True))
        page.dependencies_button.click()
        deadline = time.monotonic() + 15
        while page.busy and time.monotonic() < deadline:
            QTest.qWait(20)
        assert not page.busy and len(calls) == 1
        assert calls[0][3] == ("vcrun2013",)
        assert not manager.snapshots()  # Final confirmation belongs to LaunchPage.
    finally:
        window.close()
        app.processEvents()
