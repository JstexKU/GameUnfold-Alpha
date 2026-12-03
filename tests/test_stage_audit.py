"""Cross-stage smoke checks using disposable data and real Qt workers."""
import ctypes.util
import json
import os
import select
import signal
import struct
import subprocess
import sys
import time
import zipfile
from pathlib import Path

import pytest
from PySide6.QtCore import QSettings
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QFileDialog, QInputDialog, QMessageBox

from gameunfold.hardware.probe import discover
from gameunfold.ui.app import Window
from gameunfold.ui.launch_guidance import render


@pytest.fixture
def isolated(tmp_path, monkeypatch):
    for variable, name in (
        ("XDG_DATA_HOME", "data"), ("XDG_CONFIG_HOME", "config"),
        ("XDG_STATE_HOME", "state"), ("XDG_CACHE_HOME", "cache"),
    ):
        path = tmp_path / name
        path.mkdir()
        monkeypatch.setenv(variable, str(path))
    monkeypatch.setenv("QT_QPA_PLATFORM", os.environ.get("QT_QPA_PLATFORM", "offscreen"))
    return tmp_path


@pytest.fixture
def window(isolated):
    app = QApplication.instance() or QApplication([])
    settings = QSettings(str(isolated / "settings.ini"), QSettings.Format.IniFormat)
    instance = Window(settings, isolated / "library.sqlite3")
    yield instance
    instance.close()
    app.processEvents()


def wait_idle(page):
    deadline = time.monotonic() + 15
    while page.busy and time.monotonic() < deadline:
        QTest.qWait(20)
    assert not page.busy, "Worker did not finish"


def test_application_sigint(isolated):
    script = """
from PySide6.QtCore import QTimer
from gameunfold.ui.app import Window, main
show = Window.show
def ready(self):
    show(self)
    QTimer.singleShot(0, lambda: print("GUI_READY", flush=True))
Window.show = ready
raise SystemExit(main())
"""
    with subprocess.Popen(
        [sys.executable, "-c", script], stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        text=True,
    ) as child:
        try:
            readable, _, _ = select.select([child.stdout], [], [], 25)
            assert readable and child.stdout.readline().strip() == "GUI_READY"
            child.send_signal(signal.SIGINT)
            _, errors = child.communicate(timeout=15)
            assert child.returncode == 130, errors
        finally:
            if child.poll() is None:
                child.kill()
                child.communicate()


def test_live_hardware_probe_matches_linux_tools():
    hardware = discover()
    memory = subprocess.check_output(["free", "-b"], text=True)
    total = int(next(line for line in memory.splitlines() if line.startswith("Mem:")).split()[1])
    assert hardware.memory_total == total
    cpus = subprocess.check_output(["lscpu", "-p=CPU"], text=True)
    assert hardware.logical_cpus == len([
        line for line in cpus.splitlines() if line and not line.startswith("#")
    ])
    assert hardware.kernel == os.uname().release


def test_prefix_ui_size_and_disk_usage(window, isolated):
    exe = isolated / "demo.exe"
    exe.write_bytes(b"MZ")
    game_id = window.library.library.save("Disposable demo", exe)
    alternate = isolated / "alternate-storage"
    alternate.mkdir()
    window.library.library.set_prefix_root(game_id, alternate)
    page = window.prefixes
    window.show_page("prefixes")
    game = page.selected()
    manager = page.manager(game)
    path = manager.prepare(exe, isolated / "runner", isolated / "legacy")
    with (path / "sparse").open("wb") as handle:
        handle.truncate(8 * 1024**2)
    (path / "regular").write_bytes(b"x" * 1024**2)
    os.link(path / "regular", path / "hardlink")
    usage = manager.usage()
    allocated = int(subprocess.check_output(
        ["du", "-s", "--block-size=1", str(path)], text=True,
    ).split()[0])
    assert usage.active.allocated == allocated
    assert usage.active.logical == 9 * 1024**2
    page.refresh()
    assert page.size_button.isEnabled()
    page.size_button.click()
    wait_idle(page)
    assert "9.00 MiB (file size)" in page.status.text()
    assert f"{allocated / 1024**2:.2f} MiB (on disk)" in page.status.text()


def test_diagnostic_picker_report(window, monkeypatch):
    fixture = Path(__file__).parent / "fixtures/launch_failure.log"
    monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *_: (str(fixture), ""))
    page = window.launch
    page.analyze_button.click()
    wait_idle(page)
    assert page.diagnosis.outcome == "failure"
    assert page.diagnosis.exit_code == 1
    assert {item.code for item in page.diagnosis.findings} == {
        "missing_dll", "vc2022", "vulkan",
    }
    assert page.diagnosis_button.isEnabled()
    assert "Vulkan" in render(page.diagnosis, True)
    report = page.diagnosis_report
    assert report.stat().st_mode & 0o777 == 0o600
    data = json.loads(report.read_text())
    assert data["exit_code"] == 1 and data["outcome"] == "failure"
    assert "needed by demo.exe" not in report.read_text()


@pytest.mark.skipif(not ctypes.util.find_library("archive"), reason="libarchive unavailable")
def test_extract_ui_runs_real_worker_and_rescans(window, isolated, monkeypatch):
    source = isolated / "outer.zip"
    destination = isolated / "extracted"
    destination.mkdir()
    with zipfile.ZipFile(source, "w") as archive:
        archive.writestr("demo/archive.zip", b"PK\x03\x04")
    before = source.read_bytes()
    monkeypatch.setattr(QFileDialog, "getOpenFileNames", lambda *_: ([str(source)], ""))
    monkeypatch.setattr(QFileDialog, "getExistingDirectory", lambda *_: str(destination))
    monkeypatch.setattr(QInputDialog, "getText", lambda *_: ("", True))
    page = window.analysis
    window.show_page("installations")
    page.extract_button.click()
    wait_idle(page)
    assert page.history.count() == 1
    result = page.results[0]
    assert result.recommendation == "archive"
    assert result.findings[0].path == "demo/archive.zip"
    assert Path(result.root).parent == destination
    assert source.read_bytes() == before
    assert page.extract_button.isEnabled()
    assert not page.cancel_button.isEnabled()



def test_storage_ui_real_worker(window, isolated, monkeypatch):
    monkeypatch.setattr("gameunfold.storage.report.discover", lambda *_: [])
    paths = window.storage
    cache = isolated / "cache/gameunfold"
    cache.mkdir(parents=True)
    (cache / "sample").write_bytes(b"cache contents")
    window.show_page("storage")
    assert window.stack.currentWidget() is paths
    assert paths.scan_button.isEnabled()
    paths.scan_button.click()
    wait_idle(paths)
    assert paths.report is not None
    assert paths.report.inventory.logical == len(b"cache contents")
    assert paths.categories.rowCount() > 0
    assert paths.filesystems.rowCount() > 0
    assert paths.categories.cellWidget(0, 4) is not None
    assert paths.filesystems.cellWidget(0, 5) is not None
    assert paths.review_button.isEnabled()
    paths.review_button.click()
    assert paths.tabs.currentIndex() == 3
    assert "Observed file size" in paths.summary.text()
    window.language.setCurrentIndex(1)
    assert "Размер учтённых файлов" in paths.summary.text()
    assert (cache / "sample").read_bytes() == b"cache contents"
    assert not paths.cancel_button.isEnabled()


def test_storage_cleanup_ui(window, monkeypatch):
    monkeypatch.setattr("gameunfold.storage.report.discover", lambda *_: [])
    page = window.storage
    cache = window.downloads.root / "cache"
    cache.mkdir(parents=True, exist_ok=True)
    orphan = cache / ("a" * 32 + ".resume")
    orphan.write_bytes(b"orphan")
    os.utime(orphan, (1, 1))
    page.refresh()
    wait_idle(page)
    index = next(i for i, item in enumerate(page.report.cleanup.rows) if item.path == orphan)
    page.cleanup.selectRow(index)
    assert page.clean_button.isEnabled()
    assert "Selected eligible cache files: 1" in page.selection_summary.text()
    monkeypatch.setattr(QMessageBox, "question", lambda *_: QMessageBox.StandardButton.No)
    page.clean_selected()
    assert orphan.exists()
    monkeypatch.setattr(QMessageBox, "question", lambda *_: QMessageBox.StandardButton.Yes)
    page.clean_selected()
    wait_idle(page)
    assert not orphan.exists()
    assert not window.downloads.maintenance
    assert "Removed: 1" in page.status.text()


def test_storage_proton_navigation(window, monkeypatch):
    from types import SimpleNamespace

    from gameunfold.storage.cleanup_review import Review, ReviewItem

    page = window.storage
    path = window.proton.root / "Example"
    runner = SimpleNamespace(path=path, source="managed", name="Example")
    monkeypatch.setattr("gameunfold.ui.proton.discover", lambda *_: [runner])
    page.report = SimpleNamespace(
        cleanup=Review((ReviewItem("runner", path, "candidate"),)),
    )
    page.cleanup.setRowCount(1)
    from PySide6.QtWidgets import QTableWidgetItem
    page.cleanup.setItem(0, 0, QTableWidgetItem("Example"))
    page.cleanup.selectRow(0)
    assert page.runner_button.isEnabled()
    page.runner_button.click()
    wait_idle(window.proton)
    assert window.stack.currentWidget() is window.proton
    assert window.proton.selected_installed() == runner


def test_launch_blocked_during_proton_removal(window, monkeypatch):
    monkeypatch.setattr(window.launch, "runner_removal_busy", lambda: True)
    def unexpected(*_args):
        pytest.fail("Confirmation must not open during removal")
    monkeypatch.setattr(QMessageBox, "question", unexpected)
    assert not window.launch.launch_exe("/tmp/game.exe", "/tmp/proton")
    assert "Proton removal" in window.launch.status.text()


def test_launch_rechecks_after_confirmation(window, monkeypatch):
    blocked = [False]
    monkeypatch.setattr(window.launch, "runner_removal_busy", lambda: blocked[0])
    def confirm(*_args):
        blocked[0] = True
        return QMessageBox.StandardButton.Yes
    monkeypatch.setattr(QMessageBox, "question", confirm)
    assert not window.launch.launch_exe("/tmp/game.exe", "/tmp/proton")
    assert not window.launch.busy


def test_grouped_navigation_preserves_page_and_language(window, monkeypatch):
    from PySide6.QtCore import Qt

    from gameunfold.ui.app import NAV_GROUPS, PAGE_IDS

    monkeypatch.setattr(window, "page_changed", lambda _index: None)
    assert set(window.nav_rows) == set(PAGE_IDS)
    assert window.nav.count() == len(PAGE_IDS) + len(NAV_GROUPS)
    for key in PAGE_IDS:
        window.show_page(key)
        assert window.current_page() == key
        assert window.nav.currentItem().data(Qt.ItemDataRole.UserRole) == key
    window.show_page("storage")
    window.language.setCurrentIndex(1)
    assert window.current_page() == "storage"
    assert window.nav.currentItem().text() == "Хранилище"
    for index in range(window.nav.count()):
        item = window.nav.item(index)
        if item.data(Qt.ItemDataRole.UserRole) is None:
            assert not item.flags() & Qt.ItemFlag.ItemIsSelectable


def test_home_dashboard_navigation_and_empty_state(window):
    from types import SimpleNamespace

    page = window.home
    assert window.current_page() == "home"
    assert "Games: 0" in page.summary.text()
    game = SimpleNamespace(id=42, title="Example", favorite=True, last_played=100)
    page.library = SimpleNamespace(list=lambda: [game])
    page.refresh()
    assert "Games: 1" in page.summary.text()
    assert page.recent.item(0).text() == "Example"
    assert page.favorites.item(0).text() == "Example"
    opened = []
    page.open_game = opened.append
    page.activate(page.recent.item(0))
    assert opened == [42]
    page.buttons["library"].click()
    assert window.current_page() == "library"
    window.show_page("home")
    window.language.setCurrentIndex(1)
    assert "Игр: 1" in page.summary.text()


def test_tools_hub_routes_without_probing_on_open(window, monkeypatch):
    calls = []
    for key in ("proton", "prefixes", "hardware", "diagnostics", "graphics", "launch"):
        monkeypatch.setattr(getattr(window, key), "refresh", lambda name=key: calls.append(name))
    window.show_page("tools")
    assert window.stack.currentWidget() is window.tools
    assert calls == []
    for key, (button, _) in window.tools.entries.items():
        button.click()
        assert window.current_page() == key
        assert calls[-1] == key
        window.show_page("tools")
    assert len(calls) == 6
    window.language.setCurrentIndex(1)
    assert window.current_page() == "tools"
    assert window.tools.heading.text() == "Инструменты"


def test_ux_cross_page_game_identity_and_safe_navigation(window, isolated, monkeypatch):
    from PySide6.QtGui import QPalette

    from gameunfold.ui.theme import generate_theme

    library = window.library
    for name in ("Alpha", "Beta"):
        exe = isolated / f"{name}.exe"
        exe.write_bytes(b"MZ")
        library.library.save(name, exe)
    beta = next(game for game in library.library.list() if game.title == "Beta")
    library.library.set_favorite(beta.prefix_key, True)
    window.home.refresh()
    library.search.setText("Alpha")
    window.home.activate(window.home.favorites.item(0))
    assert window.current_page() == "library"
    assert library.views.currentWidget() is library.game_page
    assert library.selected().id == beta.id
    assert library.search.text() == ""
    palette = QPalette(QApplication.palette())
    try:
        window.store_named_theme("UX regression", generate_theme("#a7c080", True, palette))
        window.language.setCurrentIndex(window.language.findData("ru"))
        assert library.detail_key == beta.prefix_key
        assert library.game_title.text() == "Beta"
        assert library.game_tabs.tabText(0) == "Обзор"
        window.show_page("storage")
        assert window.storage.report is None
        assert not window.storage.clean_button.isEnabled()
        assert not window.storage.runner_button.isEnabled()
        window.show_page("downloads")
        assert not window.downloads.analysis_button.isEnabled()
        window.show_page("tools")
        assert window.current_page() == "tools"
        window.show_page("home")
        assert "Игр: 2" in window.home.summary.text()
        window.home.activate(window.home.favorites.item(0))
        assert library.selected().id == beta.id
        assert library.detail_key == beta.prefix_key
        calls = []
        monkeypatch.setattr(library, "play", lambda *_: calls.append("launch"))
        library.search.setText("Alpha")
        library.run_game_action(library.play_button)
        assert not calls
        assert library.detail_key is None
    finally:
        QApplication.instance().setPalette(palette)


def test_unified_add_game_routes_explicit_actions(window, monkeypatch):
    from gameunfold.ui.add_game import AddGameDialog

    calls = []
    for page, method, name in (
        (window.library, "import_exe", "exe"),
        (window.library, "import_folder", "folder"),
        (window.analysis, "choose_folder", "installer"),
        (window.analysis, "choose_archive", "archive"),
    ):
        monkeypatch.setattr(page, method, lambda key=name: calls.append(key))
    for source, page in (
        ("exe", "library"), ("folder", "library"),
        ("installer", "installations"), ("archive", "installations"),
        ("download", "downloads"),
    ):
        window.route_add_game(source)
        assert window.current_page() == page
    assert calls == ["exe", "folder", "installer", "archive"]
    window.route_add_game(None)
    assert len(calls) == 4
    dialog = AddGameDialog(window, False)
    assert dialog.source is None
    dialog.buttons["archive"].click()
    assert dialog.source == "archive"
    assert dialog.pages.currentIndex() == 1
    assert dialog.result() == 0
    assert dialog.next_button.isEnabled()
    dialog.back.click()
    assert dialog.source is None
    assert dialog.pages.currentIndex() == 0
    assert not dialog.next_button.isEnabled()
    dialog.buttons["folder"].click()
    assert dialog.source == "folder"
    assert "main EXE" in dialog.plan.text()
    dialog.next_button.click()
    assert dialog.result() == 1
    cancelled = AddGameDialog(window, False)
    cancelled.buttons["installer"].click()
    cancelled.reject()
    assert cancelled.result() == 0
    window.language.setCurrentIndex(window.language.findData("ru"))
    assert window.home.add_game_button.text() == "Добавить игру…"
    assert window.library.add_game_button.text() == "Добавить игру…"


def test_detect_game_source_signature(window, isolated, monkeypatch):
    from gameunfold.downloads.source import detect_source
    from gameunfold.ui.add_game import AddGameDialog

    archive = isolated / "misleading.exe"
    with zipfile.ZipFile(archive, "w") as handle:
        handle.writestr("game.txt", "test")
    assert detect_source(archive) == ("archive", "ZIP")
    unknown = isolated / "fake.exe"
    unknown.write_bytes(b"MZ")
    assert detect_source(unknown)[0] is None
    dialog = AddGameDialog(window, False)
    dialog.detect_file(unknown)
    assert dialog.source is None
    dialog.detect_file(archive)
    assert dialog.source == "archive"
    assert dialog.source_path == str(archive)
    assert dialog.result() == 0
    dialog.back.click()
    assert dialog.source_path is None
    calls = []
    monkeypatch.setattr(window.library, "edit_dialog", lambda *args: calls.append(args))
    window.route_add_game("exe", str(unknown))
    assert calls == [("fake", str(unknown))]


def test_installation_state_and_elapsed_time(window, isolated, monkeypatch):
    from types import SimpleNamespace

    page = window.analysis
    clock = [100.0]
    monkeypatch.setattr("gameunfold.ui.analysis.time.monotonic", lambda: clock[0])
    page.begin_install_state()
    assert page.install_phase == "preparing"
    assert page.progress.maximum() == 0
    assert not page.progress.isHidden()
    page.install_started(123)
    clock[0] = 165.0
    page.tick_installation()
    assert page.install_elapsed.text() == "Elapsed: 00:01:05"
    page.install_phase = "cancelling"
    page.install_started(123)
    assert page.install_phase == "cancelling"
    receipt = isolated / "receipt.json"
    result = SimpleNamespace(
        status="cancelled", receipt=receipt, error="", exit_code=-15, roots=(),
    )
    page.install_finished(result)
    assert page.install_phase == "cancelled"
    assert page.progress.isHidden()
    assert page.install_started_at is None
    assert "Exit code: -15" in page.install_status.text()
    clock[0] = 200.0
    page.tick_installation()
    assert page.install_elapsed_seconds == 65
    page.set_language(True)
    assert "Установка отменена" in page.install_status.text()
    assert not page.pending


def test_main_exe_suggestion_requires_structural_evidence():
    from gameunfold.downloads.candidates import Candidate, suggested_candidate

    main = Candidate("Game.exe", "x86_64", "Unity", 75, ("windows_pe", "unity_data"))
    helper = Candidate("Other.exe", "x86_64", "unknown", 30, ("windows_pe",))
    rival = Candidate("Game2.exe", "x86_64", "Godot", 70, ("windows_pe", "godot_pack"))
    assert suggested_candidate((main, helper)) == main
    assert suggested_candidate((main, rival)) is None
    assert suggested_candidate((main,), limited=True) is None
    assert suggested_candidate((helper,)) is None
    assert suggested_candidate(()) is None


def test_play_checks_blockers_before_dispatch(window, isolated, monkeypatch):
    from gameunfold.runners.preflight import Check

    page = window.library
    exe = isolated / "Game.exe"
    exe.write_bytes(b"MZ")
    page.library.save("Demo", exe)
    page.refresh()
    page.list.setCurrentRow(0)
    calls = []
    monkeypatch.setattr(page, "play", lambda *args: calls.append("play"))
    monkeypatch.setattr(page, "show_launch_blockers", lambda *_: calls.append("blocked"))
    monkeypatch.setattr(page, "launch_checks", lambda _: (Check("umu", "blocked"),))
    page.play_game()
    assert calls == ["blocked"]
    monkeypatch.setattr(page, "launch_checks", lambda _: (Check("prefix", "warning"),))
    page.play_game()
    assert calls == ["blocked", "play"]


def test_install_workflow_archive_to_library_and_blocked_launch(window, isolated, monkeypatch):
    from gameunfold.runners.preflight import Check
    from gameunfold.ui.add_game import AddGameDialog

    # Minimal synthetic PE: classification fixture, not runnable software.
    pe = bytearray(512)
    pe[:2] = b"MZ"
    struct.pack_into("<I", pe, 60, 64)
    pe[64:68] = bytes.fromhex("50450000")
    struct.pack_into("<H", pe, 68, 0x8664)
    struct.pack_into("<H", pe, 84, 2)
    struct.pack_into("<H", pe, 86, 2)
    struct.pack_into("<H", pe, 88, 0x20B)
    source = isolated / "game.zip"
    destination = isolated / "games"
    destination.mkdir()
    with zipfile.ZipFile(source, "w") as archive:
        archive.writestr("Demo/Game.exe", pe)
        archive.writestr("Demo/Game.pck", b"fixture")
    before = source.read_bytes()
    dialog = AddGameDialog(window, False)
    dialog.detect_file(source)
    assert dialog.source == "archive"
    assert not window.analysis.busy
    dialog.reject()
    assert not list(destination.iterdir())
    monkeypatch.setattr(QFileDialog, "getOpenFileNames", lambda *_: ([str(source)], ""))
    monkeypatch.setattr(QFileDialog, "getExistingDirectory", lambda *_: str(destination))
    monkeypatch.setattr(QInputDialog, "getText", lambda *_, **__: ("", False))
    window.route_add_game("archive", str(source))
    assert not window.analysis.busy
    assert not list(destination.iterdir())
    monkeypatch.setattr(QInputDialog, "getText", lambda *_, **__: ("", True))
    window.route_add_game("archive", str(source))
    page = window.analysis
    wait_idle(page)
    assert page.results
    result = page.results[0]
    assert result.candidates[0].engine == "Godot"
    assert result.candidates[0].path == "Demo/Game.exe"
    monkeypatch.setattr(QInputDialog, "getItem", lambda *args: (args[3][0], True))
    monkeypatch.setattr(QInputDialog, "getText", lambda *_, **__: ("Demo", True))
    monkeypatch.setattr(QMessageBox, "question", lambda *_: QMessageBox.StandardButton.No)
    page.choose_import()
    assert not window.library.library.list()
    monkeypatch.setattr(QMessageBox, "question", lambda *_: QMessageBox.StandardButton.Yes)
    page.choose_import()
    game, = window.library.library.list()
    assert game.title == "Demo"
    assert window.current_page() == "library"
    assert Path(game.executable).read_bytes() == pe
    assert source.read_bytes() == before
    library = window.library
    calls = []
    monkeypatch.setattr(library, "launch_checks", lambda _: (Check("umu", "blocked"),))
    monkeypatch.setattr(library, "show_launch_blockers", lambda *_: calls.append("blocked"))
    monkeypatch.setattr(library, "play", lambda *_: calls.append("launch"))
    library.play_game()
    assert calls == ["blocked"]
    assert not window.launch.busy
    assert not (isolated / "data/gameunfold/prefixes/games" / game.prefix_key).exists()


def test_prefix_restore_selection_change_blocks_dispatch(window, isolated, monkeypatch):
    exe = isolated / "demo.exe"
    exe.write_bytes(b"MZ")
    library = window.library.library
    library.save("Alpha", exe)
    other = isolated / "other.exe"
    other.write_bytes(b"MZ")
    library.save("Beta", other)
    window.show_page("prefixes")
    page = window.prefixes
    page.list.setCurrentRow(0)
    game = page.selected()
    manager = page.manager(game)
    path = manager.prepare(exe, isolated / "runner", isolated / "legacy")
    (path / "save").write_text("original")
    snapshot = manager.backup()
    (path / "save").write_text("current")
    monkeypatch.setattr(QInputDialog, "getItem", lambda *_: (snapshot.name, True))

    def confirm(*_):
        page.list.setCurrentRow(1)
        return QMessageBox.StandardButton.Yes

    monkeypatch.setattr(QMessageBox, "question", confirm)
    page.restore()
    assert not page.busy
    assert (path / "save").read_text() == "current"
    assert not page.manager(page.selected()).directory.exists()


def test_prefix_location_selection_change_blocks_dispatch(window, isolated, monkeypatch):
    exe = isolated / "demo.exe"
    exe.write_bytes(b"MZ")
    library = window.library.library
    library.save("Alpha", exe)
    other = isolated / "other.exe"
    other.write_bytes(b"MZ")
    library.save("Beta", other)
    window.show_page("prefixes")
    page = window.prefixes
    page.list.setCurrentRow(0)
    destination = isolated / "alternate"
    destination.mkdir()

    def choose(*_):
        page.list.setCurrentRow(1)
        return str(destination)

    monkeypatch.setattr(QFileDialog, "getExistingDirectory", choose)
    page.choose_location()
    assert not page.busy
    assert not list(destination.iterdir())


def test_launch_confirmation_shows_target_and_decline(window, isolated, monkeypatch):
    exe = isolated / "demo.exe"
    exe.write_bytes(b"MZ")
    runner = isolated / "runner"
    (runner / "files/bin").mkdir(parents=True)
    (runner / "files/bin/wine").touch()
    (runner / "proton").touch()
    prompts = []
    monkeypatch.setattr(QMessageBox, "exec",
                        lambda dialog: prompts.append(dialog.text()) or QMessageBox.StandardButton.No)
    page = window.launch
    assert not page.launch_exe(str(exe), str(runner))
    assert len(prompts) == 1
    assert str(exe) in prompts[0] and str(runner) in prompts[0]
    assert "sandbox" in prompts[0] and "Prefix:" in prompts[0]
    assert not page.busy


def test_steam_discovery_ui_real_worker(window, isolated, monkeypatch):
    from gameunfold.ui import steam as steam_ui

    root = isolated / "Steam"
    apps = root / "steamapps"
    (apps / "common/Demo").mkdir(parents=True)
    (apps / "common/Second").mkdir()
    for app_id, name in ((100, "Demo"), (200, "Second")):
        (apps / f"appmanifest_{app_id}.acf").write_text(
            f'"AppState" {{ "appid" "{app_id}" "name" "{name}" '
            f'"installdir" "{name}" "StateFlags" "4" }}'
        )
    monkeypatch.setattr(steam_ui, "default_roots", lambda: (root,))
    window.route_add_game("steam")
    page = window.steam
    assert window.current_page() == "steam"
    assert page.report is None and not page.busy
    page.scan_button.click()
    wait_idle(page)
    assert page.table.rowCount() == 2
    page.search.setText("200")
    assert page.table.rowCount() == 1
    page.table.selectRow(0)
    assert page.selected().app_id == 200
    window.language.setCurrentIndex(window.language.findData("ru"))
    assert page.selected().app_id == 200
    assert page.heading.text() == "Библиотека Steam"
    assert not window.library.library.list()


def test_steam_discovery_cancel_retains_previous_report(window, isolated, monkeypatch):
    from gameunfold.library.steam import SteamScan
    from gameunfold.ui import steam as steam_ui

    page = window.steam
    original = SteamScan((), (isolated,), (), False)
    page.report = original

    def interrupted(_roots, *, cancelled):
        deadline = time.monotonic() + 5
        while not cancelled() and time.monotonic() < deadline:
            time.sleep(0.01)
        if cancelled():
            raise InterruptedError("cancelled")
        raise RuntimeError("cancel not received")

    monkeypatch.setattr(steam_ui, "scan_steam", interrupted)
    page.refresh()
    page.cancel()
    wait_idle(page)
    assert page.report is original
    assert page.phase == "cancelled"
    assert page.scan_button.isEnabled()


def test_steam_import_confirmation_and_stale_selection(window, isolated, monkeypatch):
    from gameunfold.library.steam import scan_steam

    root = isolated / "Steam"
    apps = root / "steamapps"
    for app_id, name in ((100, "Demo"), (200, "Second")):
        (apps / "common" / name).mkdir(parents=True)
        (apps / f"appmanifest_{app_id}.acf").write_text(
            f'"AppState" {{ "appid" "{app_id}" "name" "{name}" '
            f'"installdir" "{name}" "StateFlags" "4" }}'
        )
    page = window.steam
    page.accept(scan_steam((root,)))
    page.table.selectRow(0)
    monkeypatch.setattr(QMessageBox, "question", lambda *_: QMessageBox.StandardButton.No)
    page.import_selected()
    assert not window.steam_records.list()

    def stale(*_):
        page.table.selectRow(1)
        return QMessageBox.StandardButton.Yes

    monkeypatch.setattr(QMessageBox, "question", stale)
    page.import_selected()
    assert not window.steam_records.list()
    monkeypatch.setattr(QMessageBox, "question", lambda *_: QMessageBox.StandardButton.Yes)
    page.import_selected()
    assert [game.app_id for game in window.steam_records.list()] == [200]
    assert not page.import_button.isEnabled()
    assert not window.library.library.list()


def test_mixed_library_source_filter_and_local_action_guard(window, isolated):
    from gameunfold.library.steam import scan_steam

    exe = isolated / "Local.exe"
    exe.write_bytes(b"MZ")
    local_id = window.library.library.save("Local", exe)
    root = isolated / "Steam"
    apps = root / "steamapps"
    (apps / "common/SteamDemo").mkdir(parents=True)
    (apps / "appmanifest_100.acf").write_text(
        '"AppState" { "appid" "100" "name" "SteamDemo" "installdir" "SteamDemo" "StateFlags" "4" }'
    )
    steam = scan_steam((root,)).games[0]
    window.steam_records.add(steam)
    window.show_page("library")
    page = window.library
    assert page.list.count() == 2
    page.list.setCurrentRow(1)
    assert page.selected() is None and page.selected_steam() == steam
    assert not page.play_button.isEnabled()
    assert not page.prefix_button.isEnabled()
    assert not page.edit.isEnabled()
    assert not page.remove_button.isEnabled()
    page.open_game_page()
    assert page.views.currentWidget() is page.steam_page
    assert page.steam_title.text() == steam.name
    page.close_game_page()
    page.source_filter.setCurrentIndex(page.source_filter.findData("steam"))
    assert page.list.count() == 1 and page.selected_steam() == steam
    page.search.setText("100")
    assert page.list.count() == 1
    window.language.setCurrentIndex(window.language.findData("ru"))
    assert page.selected_steam() == steam
    page.favorites.setChecked(True)
    assert page.list.count() == 0
    window.show_home_game(local_id)
    assert page.selected().id == local_id
    assert page.selected_steam() is None
    assert page.views.currentWidget() is page.game_page


def test_steam_reference_removal_preserves_game(window, isolated, monkeypatch):
    from gameunfold.library.steam import scan_steam

    root = isolated / "Steam"
    apps = root / "steamapps"
    folder = apps / "common/Demo"
    folder.mkdir(parents=True)
    manifest = apps / "appmanifest_100.acf"
    manifest.write_text(
        '"AppState" { "appid" "100" "name" "Demo" "installdir" "Demo" "StateFlags" "4" }'
    )
    before = manifest.read_bytes()
    game = scan_steam((root,)).games[0]
    window.steam_records.add(game)
    window.show_page("library")
    page = window.library
    page.open_game_page()
    assert page.views.currentWidget() is page.steam_page
    monkeypatch.setattr(QMessageBox, "question", lambda *_: QMessageBox.StandardButton.No)
    page.remove_steam()
    assert window.steam_records.list() == (game,)
    monkeypatch.setattr(QMessageBox, "question", lambda *_: QMessageBox.StandardButton.Yes)
    page.remove_steam()
    assert not window.steam_records.list()
    assert page.views.currentWidget() is page.browse_page
    assert manifest.read_bytes() == before and folder.is_dir()
    window.show_page("steam")
    assert not window.steam.saved


def test_steam_launch_confirmation_and_dispatch(window, isolated, monkeypatch):
    from gameunfold.library.steam import scan_steam
    from gameunfold.runners.steam import Client
    from gameunfold.ui import library as library_ui

    root = isolated / "Steam"
    apps = root / "steamapps"
    (apps / "common/Demo").mkdir(parents=True)
    (apps / "appmanifest_100.acf").write_text(
        '"AppState" { "appid" "100" "name" "Demo" "installdir" "Demo" "StateFlags" "4" }'
    )
    game = scan_steam((root,)).games[0]
    window.steam_records.add(game)
    window.show_page("library")
    page = window.library
    client = Client("native", Path("/usr/bin/steam"), ())
    monkeypatch.setattr(library_ui, "steam_clients", lambda: (client,))
    calls = []
    monkeypatch.setattr(library_ui, "dispatch_steam", lambda *args: calls.append(args))
    monkeypatch.setattr(QMessageBox, "question", lambda *_: QMessageBox.StandardButton.No)
    page.steam_play.click()
    wait_idle(page)
    assert not calls
    monkeypatch.setattr(QMessageBox, "question", lambda *_: QMessageBox.StandardButton.Yes)
    page.open_game_page()
    page.steam_detail_play.click()
    wait_idle(page)
    assert len(calls) == 1 and calls[0][:3] == (window.steam_records, game, client)
    assert not page.play_button.isEnabled()
    assert not window.launch.busy


def test_steam_probe_navigation_cancels_request(window, isolated, monkeypatch):
    from gameunfold.library.steam import scan_steam
    from gameunfold.runners.steam import Client
    from gameunfold.ui import library as library_ui

    root = isolated / "Steam"
    apps = root / "steamapps"
    (apps / "common/Demo").mkdir(parents=True)
    (apps / "appmanifest_100.acf").write_text(
        '"AppState" { "appid" "100" "name" "Demo" "installdir" "Demo" "StateFlags" "4" }'
    )
    window.steam_records.add(scan_steam((root,)).games[0])
    window.show_page("library")
    page = window.library
    client = Client("native", Path("/usr/bin/steam"), ())
    monkeypatch.setattr(library_ui, "steam_clients", lambda: (client,))
    prompts = []
    monkeypatch.setattr(QMessageBox, "question",
                        lambda *_: prompts.append(True) or QMessageBox.StandardButton.No)
    page.play_steam()
    assert page.busy
    window.show_page("steam")
    wait_idle(page)
    assert not prompts
    assert page.steam_request is None


def test_detached_steam_process_actual_handoff(window, isolated):
    marker = isolated / "detached-result.txt"
    script = (
        "import os,sys; from pathlib import Path; "
        "Path(sys.argv[1]).write_text(sys.argv[2] + ':' + os.environ.get('GU_TEST', 'missing'))"
    )
    argv = (sys.executable, "-c", script, str(marker), "argument with spaces")
    assert window.library.start_steam_client(argv, {"PATH": os.defpath, "GU_TEST": "present"})
    deadline = time.monotonic() + 15
    while time.monotonic() < deadline:
        if marker.exists() and marker.read_text() == "argument with spaces:present":
            break
        QTest.qWait(20)
    assert marker.is_file(), "Detached child did not write its result within 15 seconds"
    assert marker.read_text() == "argument with spaces:present"


def test_detached_steam_process_missing_executable(window, isolated):
    assert not window.library.start_steam_client(
        (str(isolated / "nonexistent-client"),), {"PATH": os.defpath},
    )


def test_steam_discovery_to_real_handoff_and_reference_removal(window, isolated, monkeypatch):
    from gameunfold.runners import steam
    from gameunfold.ui import steam as steam_ui

    root = isolated / "Steam"
    apps = root / "steamapps"
    folder = apps / "common/Demo"
    folder.mkdir(parents=True)
    content = folder / "game-data"
    content.write_bytes(b"unchanged")
    manifest = apps / "appmanifest_100.acf"
    manifest.write_text(
        '"AppState" { "appid" "100" "name" "Demo" "installdir" "Demo" "StateFlags" "4" }'
    )
    original = manifest.read_bytes()
    local_exe = isolated / "Local.exe"
    local_exe.write_bytes(b"MZ")
    window.library.library.save("Local", local_exe)
    local_records = window.library.library.list()

    fake = isolated / "fake-steam"
    marker = fake.with_suffix(".result")
    fake.write_text(
        f"#!{sys.executable}\n"
        "import json, sys\n"
        "from pathlib import Path\n"
        "result = Path(__file__).with_suffix('.result')\n"
        "temp = result.with_suffix('.part')\n"
        "temp.write_text(json.dumps(sys.argv[1:]))\n"
        "temp.replace(result)\n"
    )
    fake.chmod(0o700)
    monkeypatch.setattr(steam, "STEAM", fake)
    monkeypatch.setattr(steam, "FLATPAK", isolated / "missing-flatpak")
    monkeypatch.setattr(steam_ui, "default_roots", lambda: (root,))
    monkeypatch.setattr(QMessageBox, "question", lambda *_: QMessageBox.StandardButton.Yes)

    window.route_add_game("steam")
    discovery = window.steam
    discovery.scan_button.click()
    wait_idle(discovery)
    assert discovery.table.rowCount() == 1
    discovery.table.selectRow(0)
    discovery.import_button.click()
    assert len(window.steam_records.list()) == 1
    assert not discovery.import_button.isEnabled()

    window.show_page("library")
    page = window.library
    page.source_filter.setCurrentIndex(page.source_filter.findData("steam"))
    assert page.selected_steam().app_id == 100
    page.open_game_page()
    assert page.views.currentWidget() is page.steam_page
    assert page.steam_detail_play.isEnabled()
    page.steam_detail_play.click()
    wait_idle(page)
    assert "not verified" in page.status.text(), page.status.text()
    deadline = time.monotonic() + 15
    while time.monotonic() < deadline:
        if marker.exists() and marker.read_text() == '["-applaunch", "100"]':
            break
        QTest.qWait(20)
    assert marker.is_file(), f"Detached Steam fixture produced no result: {page.status.text()}"
    assert marker.read_text() == '["-applaunch", "100"]'
    assert not window.launch.busy

    marker.unlink()
    manifest.write_text(manifest.read_text().replace('"StateFlags" "4"', '"StateFlags" "2"'))
    page.steam_detail_play.click()
    wait_idle(page)
    assert "changed" in page.status.text()
    assert not marker.exists()
    manifest.write_bytes(original)
    page.steam_detail_remove.click()
    assert not window.steam_records.list()
    assert window.library.library.list() == local_records
    assert manifest.read_bytes() == original
    assert content.read_bytes() == b"unchanged"
    assert not (apps / "compatdata").exists()
    window.show_page("steam")
    assert not discovery.saved


def test_home_compact_poster_shelves(window, isolated):
    from PySide6.QtCore import QSize
    from PySide6.QtGui import QImage
    from PySide6.QtWidgets import QListView

    page = window.home
    assert page.recent.maximumHeight() == 36
    exe = isolated / "Demo.exe"
    exe.write_bytes(b"MZ")
    window.library.library.save("Demo", exe)
    game = window.library.library.list()[0]
    image = QImage(80, 120, QImage.Format.Format_RGB32)
    image.fill(0xff336699)
    cover = isolated / "cover.png"
    assert image.save(str(cover))
    window.library.library.set_cover(game.prefix_key, cover)
    window.library.library.set_favorite(game.prefix_key, True)
    page.refresh()
    assert page.favorites.viewMode() == QListView.ViewMode.IconMode
    assert page.favorites.gridSize() == QSize(124, 164)
    assert page.favorites.maximumHeight() == 184
    assert not page.favorites.item(0).icon().isNull()
    assert page.favorites.item(0).text() == "Demo"
    window.show()
    QTest.qWait(20)
    assert not page.favorites.viewport().grab().isNull()


def test_metadata_timeout_retains_selected_appid_for_retry(window, isolated, monkeypatch):
    exe = isolated / "Demo.exe"
    exe.write_bytes(b"MZ")
    page = window.library
    page.library.save("Demo", exe)
    window.show_page("library")
    game = page.selected()
    requests = []

    def timeout(value, locale, **_kwargs):
        requests.append((value, locale))
        raise TimeoutError("read timed out")

    monkeypatch.setattr(page.metadata, "refresh", timeout)
    page.start_metadata_task((game, None, "english"), "details", 5200620)
    wait_idle(page)
    assert page.metadata_retry == (game, None, "english", 5200620)
    assert "5200620" in page.status.text()
    assert page.compatibility.mapping(game.prefix_key) is None

    def choose_retry(*args):
        return next(label for label in args[3] if label.endswith("5200620")), True

    monkeypatch.setattr(QInputDialog, "getItem", choose_retry)
    page.show_metadata()
    wait_idle(page)
    assert requests == [(5200620, "english"), (5200620, "english")]
    assert page.library.list() == [game]


def test_library_poster_grid_and_list_fallback(window, isolated):
    from PySide6.QtCore import QSize
    from PySide6.QtWidgets import QListView

    from gameunfold.library.steam import scan_steam
    from gameunfold.ui.posters import SOURCE_ROLE, PosterDelegate

    page = window.library
    exe = isolated / "Local.exe"
    exe.write_bytes(b"MZ")
    page.library.save("Local", exe)
    root = isolated / "Steam"
    apps = root / "steamapps"
    (apps / "common/Demo").mkdir(parents=True)
    (apps / "appmanifest_100.acf").write_text(
        '"AppState" { "appid" "100" "name" "Demo" "installdir" "Demo" "StateFlags" "4" }'
    )
    window.steam_records.add(scan_steam((root,)).games[0])
    window.show_page("library")
    assert isinstance(page.list.itemDelegate(), PosterDelegate)
    assert page.list.gridSize() == QSize(160, 254)
    assert page.list.item(0).data(SOURCE_ROLE) == "Local"
    assert page.list.item(1).data(SOURCE_ROLE) == "Steam"
    assert page.list.item(0).icon().isNull()
    page.list.setCurrentRow(1)
    window.show()
    QTest.qWait(30)
    assert not page.list.viewport().grab().isNull()
    page.view.setCurrentIndex(page.view.findData("list"))
    assert page.list.viewMode() == QListView.ViewMode.ListMode
    assert page.selected_steam().app_id == 100
    QTest.qWait(30)
    assert not page.list.viewport().grab().isNull()
    page.open_game_page()
    assert not page.steam_cover.pixmap().isNull()


def test_detail_hero_and_source_specific_controls(window, isolated):
    from gameunfold.library.steam import scan_steam

    page = window.library
    exe = isolated / "Local.exe"
    exe.write_bytes(b"MZ")
    page.library.save("Local", exe)
    root = isolated / "Steam"
    apps = root / "steamapps"
    (apps / "common/Demo").mkdir(parents=True)
    (apps / "appmanifest_100.acf").write_text(
        '"AppState" { "appid" "100" "name" "Demo" "installdir" "Demo" "StateFlags" "4" }'
    )
    window.steam_records.add(scan_steam((root,)).games[0])
    window.show_page("library")
    page.list.setCurrentRow(0)
    page.open_game_page()
    assert page.game_play.property("primaryAction") is True
    assert page.game_actions[0] == (page.play_button, page.game_play)
    assert page.game_source.text() == "Local game"
    assert str(exe) not in page.game_summary.text()
    assert str(exe) in page.game_technical.text()
    assert page.game_tabs.count() == 4
    page.close_game_page()
    page.advanced_button.setChecked(True)
    page.list.setCurrentRow(1)
    assert page.play_button.isHidden()
    assert page.advanced_button.isHidden()
    assert page.advanced.isHidden()
    assert not page.steam_play.isHidden()
    page.open_game_page()
    assert page.steam_source.text() == "Steam"
    assert "AppID: 100" in page.steam_location.text()
    assert str(apps / "common/Demo") in page.steam_location.text()
    assert page.steam_detail_play.property("primaryAction") is True
    page.close_game_page()
    page.list.setCurrentRow(0)
    assert not page.play_button.isHidden()
    assert not page.advanced_button.isHidden()
    assert page.steam_play.isHidden()


def test_steam_service_filter_is_reversible(window, isolated):
    from gameunfold.library.steam import SteamGame, SteamScan

    page = window.steam
    game = SteamGame(100, "Demo", isolated, isolated)
    tool = SteamGame(1161040, "Proton BattlEye Runtime", isolated, isolated)
    page.accept(SteamScan((game, tool), (isolated,), (), False))
    assert page.visible_games == (game,)
    assert page.issues.isHidden()
    page.show_services.setChecked(True)
    assert page.visible_games == (game, tool)
    page.search.setText("1161040")
    assert page.visible_games == (tool,)
    page.show_services.setChecked(False)
    assert not page.visible_games
    assert not page.import_button.isEnabled()


def test_add_game_friendly_source_groups_and_review(window, isolated):
    from gameunfold.ui.add_game import NEXT_LABELS, SOURCES, AddGameDialog

    dialog = AddGameDialog(window, False)
    assert len(dialog.source_cards) == 3
    assert set(dialog.buttons) == {key for key, *_ in SOURCES}
    assert dialog.next_button.isHidden()
    for key, button in dialog.buttons.items():
        assert sum(card.isAncestorOf(button) for card in dialog.source_cards) == 1
        button.click()
        assert dialog.source == key
        assert dialog.next_button.text() == NEXT_LABELS[key][0]
        assert dialog.next_button.isEnabled()
        assert not dialog.next_button.isHidden()
        assert dialog.result() == 0
        dialog.back.click()
        assert dialog.source is None
        assert dialog.source_path is None
        assert dialog.next_button.isHidden()
    archive = isolated / "demo.zip"
    with zipfile.ZipFile(archive, "w") as handle:
        handle.writestr("game.txt", "test")
    unknown = isolated / "unknown.txt"
    unknown.write_text("unknown")
    dialog.detect_file(unknown)
    assert dialog.detect_status.text()
    dialog.detect_file(archive)
    assert dialog.source_label.text().splitlines()[-2:] == [str(archive), "ZIP"]
    assert not dialog.detect_status.text()
    assert dialog.source_path == str(archive)
    assert not window.analysis.busy
    dialog.back.click()
    assert not dialog.source_label.text()
    assert not dialog.plan.text()
    russian = AddGameDialog(window, True)
    russian.buttons["steam"].click()
    assert russian.next_button.text() == "Открыть Steam"
    assert russian.step_title.text() == "Что будет дальше?"
    russian.reject()
    assert not window.analysis.busy


def test_steam_friendly_discovery_and_details(window, isolated, monkeypatch):
    from gameunfold.library.steam import SteamScan, scan_steam

    page = window.steam
    window.show_page("steam")
    assert page.details_panel.isHidden()
    assert page.table.isHidden()
    assert not page.empty_hint.isHidden()
    assert all(page.table.isColumnHidden(i) for i in (1, 2, 3))
    root = isolated / "Steam"
    apps = root / "steamapps"
    (apps / "common/Demo").mkdir(parents=True)
    (apps / "appmanifest_100.acf").write_text(
        '"AppState" { "appid" "100" "name" "Demo" "installdir" "Demo" "StateFlags" "4" }'
    )
    report = scan_steam((root,))
    page.accept(SteamScan(report.games, report.libraries, ("Fixture warning",), False))
    assert not page.table.isHidden()
    assert page.empty_hint.isHidden()
    assert not page.warning_hint.isHidden()
    assert page.issues.isHidden()
    page.table.selectRow(0)
    assert page.import_button.isEnabled()
    page.details_toggle.click()
    assert not page.details_panel.isHidden()
    assert not page.issues.isHidden()
    assert all(not page.table.isColumnHidden(i) for i in (1, 2, 3))
    assert page.selected().app_id == 100
    page.details_toggle.click()
    monkeypatch.setattr(QMessageBox, "question", lambda *_: QMessageBox.StandardButton.Yes)
    page.import_button.click()
    assert page.import_button.isHidden()
    assert "Already in" in page.selection_hint.text()
    assert page.table.item(0, 4).text() == "Added"
    window.language.setCurrentIndex(window.language.findData("ru"))
    assert page.details_panel.isHidden()
    assert page.selected().app_id == 100
    assert page.table.item(0, 4).text() == "Добавлена"
    page.library_button.click()
    assert window.current_page() == "library"
    assert window.library.visible_steam[0].app_id == 100


def test_prefix_friendly_environment_and_save_tools(window, isolated):
    page = window.prefixes
    window.show_page("prefixes")
    assert page.details_panel.isHidden()
    assert page.list.isHidden()
    assert not page.empty_hint.isHidden()
    assert page.save_backup_button.isHidden()
    exe = isolated / "Demo.exe"
    exe.write_bytes(b"MZ")
    window.library.library.save("Demo", exe)
    page.refresh()
    game = page.selected()
    manager = page.manager(game)
    assert "Created on first launch" in page.environment_summary.text()
    assert str(manager.path) not in page.environment_summary.text()
    assert page.save_backup_button.isEnabled()
    assert not page.backup_button.isEnabled()
    assert page.location.isEnabled()
    path = manager.prepare(exe, isolated / "runner", isolated / "legacy")
    (path / "save").write_text("original")
    manager.backup()
    page.refresh()
    assert "Environment initialized" in page.environment_summary.text()
    assert "Environment backups available" in page.environment_summary.text()
    page.details_toggle.click()
    assert not page.details_panel.isHidden()
    assert str(path) in page.info.text()
    assert page.backup_button.isEnabled()
    assert page.restore_button.isEnabled()
    assert not page.location.isEnabled()
    page.set_language(True)
    assert page.details_toggle.isChecked()
    assert "Окружение создано" in page.environment_summary.text()
    page.details_toggle.click()
    assert page.details_panel.isHidden()
    assert not page.save_backup_button.isHidden()
    assert not page.cancel_save_button.isEnabled()
    assert page.cancel_save_button.isHidden()
    assert (path / "save").read_text() == "original"


def test_ux_all_pages_theme_language_and_keyboard(window, monkeypatch):
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QPalette

    from gameunfold.ui.app import BASIC_NAV, PAGE_IDS

    app = QApplication.instance()
    original = QPalette(app.palette())
    calls = []
    monkeypatch.setattr(window, "page_changed", calls.append)
    try:
        window.show()
        for mode in ("system", "graphite", "paper"):
            window.theme.setCurrentIndex(window.theme.findData(mode))
            for language, dimensions in (("en", (1050, 680)), ("ru", (800, 480))):
                window.language.setCurrentIndex(window.language.findData(language))
                window.resize(*dimensions)
                for key in PAGE_IDS:
                    window.show_page(key)
                    app.processEvents()
                    assert window.current_page() == key
                    assert window.stack.currentWidget().isVisible()
                    assert window.nav.currentItem().data(Qt.ItemDataRole.UserRole) == key
                    assert not window.stack.currentWidget().grab().isNull()
                    visible = {name for name, row in window.nav_rows.items()
                               if not window.nav.item(row).isHidden()}
                    assert visible == BASIC_NAV | {key}
                assert window.nav.accessibleName()
                assert window.library.search.accessibleName()
                assert window.steam.table.accessibleName()
                assert window.launch.exe_label.buddy() is window.launch.exe
                assert window.launch.runner.accessibleName() == window.launch.runner_label.text()
                assert window.theme_label.buddy() is window.theme
        window.show_page("home")
        window.nav.setFocus()
        QTest.keyClick(window.nav, Qt.Key.Key_Down)
        assert window.current_page() == "library"
        assert calls
        assert not any(page.busy for page in (
            window.launch, window.proton, window.hardware, window.diagnostics,
            window.graphics, window.prefixes, window.storage, window.steam, window.analysis,
        ))
    finally:
        app.setPalette(original)


def test_ux_expanded_launch_scroll_and_preserved_result(window, isolated, monkeypatch):
    from gameunfold.runners.proton import Proton
    from gameunfold.ui.launch import LaunchPage

    monkeypatch.setattr(window, "page_changed", lambda _index: None)
    page = LaunchPage(window.settings)
    try:
        page.resize(600, 300)
        page.show()
        page.options_toggle.click()
        page.log_toggle.click()
        QApplication.processEvents()
        assert page.page_scroll.widget().isAncestorOf(page.output)
        assert page.page_scroll.verticalScrollBar().maximum() > 0
        page.page_scroll.ensureWidgetVisible(page.output)
        assert page.page_scroll.verticalScrollBar().value() > 0
        page.log = isolated / "previous.log"
        page.operation = "launch"
        page.accept(1)
        status = page.status.text()
        page.operation = "scan"
        page.accept([Proton("GE-Proton", isolated / "runner", "managed")])
        assert page.status.text() == status
        assert page.status.property("themeRole") == "error"
    finally:
        page.close()
        QApplication.processEvents()


def test_deck_compact_navigation_preserves_routes_and_preferences(window, isolated, monkeypatch):
    from PySide6.QtCore import Qt

    from gameunfold.ui.app import BASIC_NAV, COMPACT_NAV_WIDTH, PAGE_IDS, Window

    calls = []
    monkeypatch.setattr(window, "page_changed", calls.append)
    window.show()
    window.resize(1280, 800)
    QApplication.processEvents()
    assert window.navigation_layout.currentData() == "auto"
    assert not window.compact_navigation
    window.show_page("settings")
    window.navigation_layout.setCurrentIndex(window.navigation_layout.findData("compact"))
    QApplication.processEvents()
    assert window.compact_navigation
    assert window.sidebar.width() == 64
    assert window.current_page() == "settings"
    assert calls == [11]
    item = window.nav.item(window.nav_rows["settings"])
    assert item.text() == ""
    assert item.toolTip() == "Settings"
    assert item.data(Qt.ItemDataRole.AccessibleTextRole) == "Settings"
    assert not item.icon().isNull()
    assert all(header.isHidden() for header in window.nav_headers.values())
    for key in PAGE_IDS:
        window.show_page(key)
        assert window.current_page() == key
        assert {name for name, row in window.nav_rows.items()
                if not window.nav.item(row).isHidden()} == BASIC_NAV | {key}
    window.navigation_mode.click()
    assert all(not window.nav.item(row).isHidden() for row in window.nav_rows.values())
    window.language.setCurrentIndex(window.language.findData("ru"))
    assert window.nav.item(window.nav_rows["settings"]).toolTip() == "Настройки"
    assert window.navigation_layout_label.buddy() is window.navigation_layout
    assert window.compact_navigation
    window.show_page("home")
    window.navigation_mode.click()
    window.nav.setFocus()
    QTest.keyClick(window.nav, Qt.Key.Key_Down)
    assert window.current_page() == "library"
    window.navigation_layout.setCurrentIndex(window.navigation_layout.findData("full"))
    assert not window.compact_navigation
    assert window.nav.currentItem().text() == "Библиотека"
    window.navigation_layout.setCurrentIndex(window.navigation_layout.findData("auto"))
    window.resize(COMPACT_NAV_WIDTH - 80, 650)
    QApplication.processEvents()
    assert window.compact_navigation == (window.width() < COMPACT_NAV_WIDTH)
    window.resize(1280, 800)
    QApplication.processEvents()
    assert not window.compact_navigation
    window.navigation_layout.setCurrentIndex(window.navigation_layout.findData("compact"))
    assert window.settings.value("ui/navigation_layout") == "compact"
    window.close()
    restored = Window(window.settings, isolated / "library.sqlite3")
    try:
        assert restored.navigation_layout.currentData() == "compact"
        assert restored.compact_navigation
        assert restored.language.currentData() == "ru"
    finally:
        restored.close()
        QApplication.processEvents()


def test_deck_library_reflow_keeps_game_identity_and_view(window, isolated, monkeypatch):
    from PySide6.QtCore import QSize
    from PySide6.QtWidgets import QBoxLayout

    page = window.library
    for name in ("Alpha", "Beta"):
        exe = isolated / f"{name}.exe"
        exe.write_bytes(b"MZ")
        page.library.save(name, exe)
    window.show_page("library")
    page.list.setCurrentRow(1)
    key = page.selected().prefix_key
    item = page.list.currentItem()
    monkeypatch.setattr(page, "populate", lambda *_: pytest.fail("resize repopulated library"))
    page.reflow(1100)
    assert page.list.gridSize() == QSize(160, 254)
    for width in (700, 430):
        page.reflow(width)
        assert page.list.currentItem() is item
        assert page.selected().prefix_key == key
        assert page.list.gridSize() == QSize(132, 208)
        assert page.filters.itemAtPosition(0, 0).widget() is page.search
        assert page.filters.itemAtPosition(1, 0).widget() is page.source_filter
        assert page.browse_actions.itemAtPosition(1, 0).widget() is page.detail_button
        assert page.browse_header.direction() == QBoxLayout.Direction.TopToBottom
    page.open_game_page()
    assert page.detail_key == key
    assert page.game_cover.size() == QSize(108, 144)
    assert not page.game_cover.pixmap().isNull()
    page.reflow(1100)
    assert page.detail_key == key
    assert page.game_cover.size() == QSize(156, 208)
    assert not page.game_cover.pixmap().isNull()
    assert page.browse_actions.itemAtPosition(0, 2).widget() is page.detail_button
    page.close_game_page()
    page.view.setCurrentIndex(page.view.findData("list"))
    page.reflow(430)
    assert page.list.iconSize() == QSize(44, 60)
    assert not page.list.gridSize().isValid()
    assert page.selected().prefix_key == key
    assert window.settings.value("library/view") == "list"


def test_deck_home_shelves_reflow_without_refresh(window, isolated, monkeypatch):
    from PySide6.QtCore import QSize

    exe = isolated / "Demo.exe"
    exe.write_bytes(b"MZ")
    library = window.library.library
    library.save("Demo", exe)
    game = library.list()[0]
    library.set_favorite(game.prefix_key, True)
    page = window.home
    page.refresh()
    page.favorites.setCurrentRow(0)
    item = page.favorites.currentItem()
    monkeypatch.setattr(library, "list", lambda: pytest.fail("resize reloaded library"))
    page.reflow(600)
    assert page.favorites.gridSize() == QSize(108, 144)
    assert page.favorites.maximumHeight() == 164
    assert page.favorites.currentItem() is item
    assert page.recent.maximumHeight() == 36
    page.reflow(1100)
    assert page.favorites.gridSize() == QSize(124, 164)
    assert page.favorites.maximumHeight() == 184
    assert page.favorites.currentItem() is item


def test_deck_touch_density_and_dialogs(window, isolated, monkeypatch):
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QDialog, QDialogButtonBox

    from gameunfold.ui.add_game import AddGameDialog
    from gameunfold.ui.app import Window
    from gameunfold.ui.library import GameDialog
    from gameunfold.ui.theme import TOUCH_STYLE

    monkeypatch.setattr(window, "page_changed", lambda _index: None)
    monkeypatch.setattr(window.library, "runner_options", lambda: ())
    monkeypatch.setattr(window.library, "gpu_options", lambda: ())
    window.show()
    window.resize(1000, 480)
    window.show_page("settings")
    QApplication.processEvents()
    assert not window.touch_controls.isChecked()
    assert TOUCH_STYLE not in window.styleSheet()
    before = window.navigation_mode.sizeHint().height()
    window.touch_controls.click()
    QApplication.processEvents()
    assert TOUCH_STYLE in window.styleSheet()
    assert window.navigation_mode.sizeHint().height() > before
    assert window.settings.value("ui/touch_controls", type=bool)
    assert window.current_page() == "settings"
    window.theme.setCurrentIndex(window.theme.findData("graphite"))
    assert TOUCH_STYLE in window.styleSheet()
    window.language.setCurrentIndex(window.language.findData("ru"))
    assert "сенсорного" in window.touch_controls.text()
    window.show_page("library")
    wizard = AddGameDialog(window, True)
    wizard.resize(600, 320)
    wizard.show()
    wizard.choose("archive")
    QApplication.processEvents()
    assert wizard.review_scroll.widget().isAncestorOf(wizard.plan)
    assert not wizard.review_scroll.isAncestorOf(wizard.next_button)
    assert wizard.next_button.isVisible()
    assert wizard.cancel_buttons.isVisible()
    QTest.keyClick(wizard, Qt.Key.Key_Escape)
    assert wizard.result() == QDialog.DialogCode.Rejected
    dialog = GameDialog(window.library, "Demo", "/demo/game.exe")
    dialog.resize(600, 300)
    dialog.show()
    QApplication.processEvents()
    assert dialog.form_scroll.widget().isAncestorOf(dialog.arguments)
    assert not dialog.form_scroll.isAncestorOf(dialog.buttons)
    assert dialog.form_scroll.verticalScrollBar().maximum() > 0
    dialog.form_scroll.ensureWidgetVisible(dialog.arguments)
    assert dialog.form_scroll.verticalScrollBar().value() > 0
    assert dialog.buttons.button(QDialogButtonBox.StandardButton.Cancel).isVisible()
    dialog.buttons.button(QDialogButtonBox.StandardButton.Cancel).click()
    assert dialog.result() == QDialog.DialogCode.Rejected
    window.close()
    restored = Window(window.settings, isolated / "library.sqlite3")
    try:
        assert restored.touch_controls.isChecked()
        assert TOUCH_STYLE in restored.styleSheet()
        restored.touch_controls.click()
        assert TOUCH_STYLE not in restored.styleSheet()
        assert not restored.settings.value("ui/touch_controls", type=bool)
        assert restored.theme.currentData() == "graphite"
    finally:
        restored.close()
        QApplication.processEvents()


def test_deck_controller_modal_guard_and_foreground(window, monkeypatch):
    from PySide6.QtWidgets import QDialog, QPushButton, QVBoxLayout

    from gameunfold.input.controller import ControllerUnavailable

    class FakePad:
        buttons = frozenset()
        closed = False

        def read(self):
            return self.buttons

        def close(self):
            self.closed = True

    pad = FakePad()
    controller = window.controller
    controller.factory = lambda: pad
    monkeypatch.setattr(window, "page_changed", lambda _index: None)
    window.show()
    window.show_page("settings")
    window.activateWindow()
    QApplication.processEvents()
    window.controller_enabled.setChecked(True)
    controller.timer.stop()
    assert controller.backend is pad
    assert window.settings.value("ui/controller_enabled", type=bool)
    monkeypatch.setattr(controller, "active_target", lambda: window)
    window.nav.setFocus()
    QApplication.processEvents()
    controller.poll()
    pad.buttons = frozenset(("b",))
    controller.poll()
    assert window.current_page() == "home"
    window.show_page("settings")
    controller.poll()
    assert window.current_page() == "settings"
    pad.buttons = frozenset()
    controller.poll()
    monkeypatch.setattr(controller, "active_target", lambda: None)
    pad.buttons = frozenset(("b",))
    controller.poll()
    monkeypatch.setattr(controller, "active_target", lambda: window)
    controller.poll()
    assert window.current_page() == "settings"
    dialog = QDialog(window)
    layout = QVBoxLayout(dialog)
    approve = QPushButton("Approve")
    cancel = QPushButton("Cancel")
    layout.addWidget(approve)
    layout.addWidget(cancel)
    accepted = []
    approve.clicked.connect(lambda: accepted.append(True))
    dialog.show()
    dialog.activateWindow()

    # X11 activation is asynchronous. Establish actual Qt focus before
    # injecting controller samples; do not retry the controller action.
    deadline = time.monotonic() + 5
    while QApplication.activeWindow() is not dialog and time.monotonic() < deadline:
        QTest.qWait(20)
    assert QApplication.activeWindow() is dialog, "Test dialog did not become active"
    approve.setFocus()
    QApplication.processEvents()
    assert QApplication.focusWidget() is approve, "Test dialog initial focus is not Approve"
    monkeypatch.setattr(controller, "active_target", lambda: dialog)
    pad.buttons = frozenset()
    controller.poll()
    pad.buttons = frozenset(("a",))
    controller.poll()
    assert not accepted
    pad.buttons = frozenset()
    controller.poll()
    pad.buttons = frozenset(("rightshoulder",))
    controller.poll()
    QApplication.processEvents()
    assert cancel.hasFocus()
    pad.buttons = frozenset()
    controller.poll()
    pad.buttons = frozenset(("leftshoulder",))
    controller.poll()
    QApplication.processEvents()
    assert approve.hasFocus()
    pad.buttons = frozenset()
    controller.poll()
    pad.buttons = frozenset(("a",))
    controller.poll()
    assert accepted == [True]
    controller.poll()
    assert accepted == [True]
    dialog.close()
    window.controller_enabled.setChecked(False)
    assert pad.closed
    assert controller.backend is None

    def unavailable():
        raise ControllerUnavailable("fixture")

    controller.factory = unavailable
    window.controller_enabled.setChecked(True)
    assert controller.status == "unavailable"
    assert not controller.timer.isActive()
    window.controller_enabled.setChecked(False)


def test_deck_screen_keyboard_applies_text_only_and_persists(window, isolated, monkeypatch):
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QAction
    from PySide6.QtWidgets import QLineEdit

    from gameunfold.ui.app import Window
    from gameunfold.ui.keyboard import ACTION_NAME, LAYOUTS, SYMBOLS

    monkeypatch.setattr(window, "page_changed", lambda _index: None)
    window.show()
    window.show_page("library")
    window.activateWindow()
    field = window.library.search
    field.setText("old")
    field.setFocus()
    QApplication.processEvents()
    assert not window.keyboard_access.enabled
    window.keyboard_enabled.setChecked(True)
    access = window.keyboard_access
    access.add_action(field)
    assert field.findChild(QAction, ACTION_NAME) is not None
    monkeypatch.setattr(QApplication, "activeWindow", lambda: field.window())
    assert access.open_for(field)
    dialog = access.dialog
    dialog.draft.clear()
    dialog.character_rows[1][0].click()
    assert dialog.draft.text() == "q"
    dialog.layout_button.click()
    dialog.shift_button.click()
    dialog.character_rows[1][0].click()
    assert dialog.draft.text() == "qЙ"
    assert dialog.space_button.text() == "Русский"
    dialog.symbol_button.click()
    assert dialog.symbol_page == 1
    assert dialog.symbol_button.text() == "ABC"
    assert dialog.shift_button.text() == "#+="
    dialog.character_rows[3][3].click()
    assert dialog.draft.text() == "qЙ!"
    dialog.shift_button.click()
    assert dialog.symbol_page == 2
    assert dialog.character_rows[0][0].text() == "["
    dialog.shift_button.click()
    assert dialog.symbol_page == 1
    dialog.character_rows[1][7].click()
    assert dialog.draft.text() == "qЙ!&"
    dialog.backspace_button.click()
    assert dialog.draft.text() == "qЙ!"
    dialog.symbol_button.click()
    assert dialog.symbol_page == 0
    assert dialog.language == "ru"
    assert dialog.last_character_row.itemAt(0).widget() is dialog.shift_button
    assert dialog.last_character_row.itemAt(dialog.last_character_row.count() - 1).widget() is dialog.backspace_button
    assert dialog.bottom_row.itemAt(3).widget() is dialog.space_button
    assert dialog.bottom_row.itemAt(5).widget() is dialog.enter_button
    assert sum(dialog.bottom_row.stretch(i) for i in range(3)) == sum(
        dialog.bottom_row.stretch(i) for i in (4, 5)
    )
    assert dialog.bottom_row.stretch(3) > dialog.bottom_row.stretch(5)
    assert len(set("".join(LAYOUTS["ru"])) - set("1234567890")) == 33
    assert set(":/?&=%+-_[]{}\\!@#$^*~|") <= set("".join("".join(row) for row in SYMBOLS))
    assert dialog.enter_button not in dialog.key_buttons
    assert dialog.close_button not in dialog.key_buttons
    dialog.backspace_button.click()
    assert dialog.draft.text() == "qЙ"
    dialog.left_button.click()
    assert dialog.draft.cursorPosition() == 1
    dialog.space_button.click()
    assert dialog.draft.text() == "q Й"
    dialog.delete_button.click()
    assert dialog.draft.text() == "q "
    dialog.left_button.click()
    dialog.right_button.click()
    assert dialog.draft.cursorPosition() == 2
    dialog.draft.selectAll()
    dialog.backspace_button.click()
    assert dialog.draft.text() == ""
    for button in (dialog.backspace_button, dialog.space_button, dialog.delete_button):
        assert button in dialog.key_buttons
    assert field.text() == "old"
    dialog.close_button.click()
    assert field.text() == "old"
    assert access.dialog is None
    assert access.open_for(field)
    dialog = access.dialog
    dialog.draft.setText("новая игра")
    submitted = []
    field.returnPressed.connect(lambda: submitted.append(True))
    dialog.enter_button.click()
    assert field.text() == "новая игра"
    assert not submitted
    secret = QLineEdit(window)
    secret.setEchoMode(QLineEdit.EchoMode.Password)
    secret.show()
    assert not access.open_for(secret)
    secret.setEchoMode(QLineEdit.EchoMode.Normal)
    secret.setReadOnly(True)
    assert not access.open_for(secret)
    field.setFocus()
    QTest.keyClick(field, Qt.Key.Key_F8)
    assert access.dialog is not None
    access.dialog.draft.setText("discard")
    QTest.keyClick(access.dialog, Qt.Key.Key_Escape)
    assert access.dialog is None
    assert field.text() == "новая игра"
    assert access.open_for(field)
    access.dialog.draft.setText("accepted by keyboard")
    QTest.keyClick(access.dialog.draft, Qt.Key.Key_Return)
    assert access.dialog is None
    assert field.text() == "accepted by keyboard"
    assert not submitted
    window.language.setCurrentIndex(window.language.findData("ru"))
    assert window.keyboard_enabled.text() == "Экранная клавиатура"
    window.close()
    restored = Window(window.settings, isolated / "library.sqlite3")
    try:
        assert restored.keyboard_enabled.isChecked()
        assert restored.keyboard_access.enabled
        restored.keyboard_enabled.setChecked(False)
        assert not restored.keyboard_access.enabled
        assert not restored.settings.value("ui/screen_keyboard", type=bool)
    finally:
        restored.close()
        QApplication.processEvents()


def test_deck_handheld_session_and_fullscreen_restore(window, isolated, monkeypatch):
    from gameunfold.ui.app import Window
    from gameunfold.ui.theme import TOUCH_STYLE

    settings = window.settings
    window.close()
    handheld = Window(settings, isolated / "library.sqlite3", handheld=True)
    try:
        monkeypatch.setattr(handheld, "page_changed", lambda _index: None)
        handheld.show()
        QApplication.processEvents()
        assert handheld.compact_navigation
        assert TOUCH_STYLE in handheld.styleSheet()
        assert handheld.keyboard_access.enabled
        assert not handheld.touch_controls.isChecked()
        assert not handheld.keyboard_enabled.isChecked()
        assert not handheld.controller_enabled.isChecked()
        assert not settings.value("ui/touch_controls", False, type=bool)
        assert not settings.value("ui/screen_keyboard", False, type=bool)
        geometry = handheld.saveGeometry()
        handheld.set_fullscreen(True)
        QApplication.processEvents()
        assert handheld.isFullScreen()
        assert not handheld.exit_fullscreen.isHidden()
        assert handheld._normal_geometry == geometry
        handheld.exit_fullscreen.click()
        QApplication.processEvents()
        assert not handheld.isFullScreen()
        assert handheld.exit_fullscreen.isHidden()
        handheld.language.setCurrentIndex(handheld.language.findData("ru"))
        assert "Портативный сеанс" in handheld.handheld_hint.text()
        handheld.show_page("launch")
        handheld.return_page = "library"
        handheld.launch.launch_completed.emit(False)
        assert handheld.current_page() == "launch"
        assert handheld.return_page is None
        handheld.return_page = "library"
        handheld.launch.launch_completed.emit(True)
        assert handheld.current_page() == "library"
        handheld.return_page = "library"
        handheld.show_page("settings")
        handheld.launch.launch_completed.emit(True)
        assert handheld.current_page() == "settings"
        handheld.set_fullscreen(True)
        saved = handheld._normal_geometry
        handheld.close()
        assert settings.value("geometry") == saved
    finally:
        handheld.close()
    desktop = Window(settings, isolated / "library.sqlite3")
    try:
        assert not desktop.handheld
        assert not desktop.isFullScreen()
        assert TOUCH_STYLE not in desktop.styleSheet()
        assert not desktop.keyboard_access.enabled
    finally:
        desktop.close()
        QApplication.processEvents()


def test_deck_launch_completion_requires_observed_process(window):
    from PySide6.QtCore import QThread

    page = window.launch
    results = []
    page.launch_completed.connect(results.append)
    for operation, observed, code, expected in (
        ("launch", False, 0, False),
        ("launch", True, 0, True),
        ("launch", True, 1, False),
    ):
        page.operation = operation
        page.process_observed = observed
        page.clean_exit = False
        page.thread = QThread(page)
        page.accept(code)
        page.finished()
        assert results[-1] is expected
    page.operation = "launch"
    page.process_observed = True
    page.clean_exit = False
    page.thread = QThread(page)
    page.fail("fixture failure")
    page.finished()
    assert results[-1] is False


def test_deck_cross_page_and_keyboard_render_matrix(isolated, monkeypatch):
    from PySide6.QtGui import QPalette

    from gameunfold.ui.app import BASIC_NAV, PAGE_IDS, Window
    from gameunfold.ui.keyboard import LAYOUTS, SYMBOLS, ScreenKeyboard

    app = QApplication.instance() or QApplication([])
    original = QPalette(app.palette())
    settings = QSettings(str(isolated / "handheld.ini"), QSettings.Format.IniFormat)
    window = Window(settings, isolated / "handheld.sqlite3", handheld=True)
    monkeypatch.setattr(window, "page_changed", lambda _index: None)
    try:
        window.show()
        for theme, language, size in (
            ("graphite", "ru", (1280, 800)),
            ("paper", "en", (1000, 600)),
        ):
            window.theme.setCurrentIndex(window.theme.findData(theme))
            window.language.setCurrentIndex(window.language.findData(language))
            window.resize(*size)
            app.processEvents()
            assert window.compact_navigation
            assert window.keyboard_access.enabled
            for key in PAGE_IDS:
                window.show_page(key)
                app.processEvents()
                assert window.current_page() == key
                assert window.stack.currentWidget().isVisible()
                assert not window.stack.currentWidget().grab().isNull()
                assert {name for name, row in window.nav_rows.items()
                        if not window.nav.item(row).isHidden()} == BASIC_NAV | {key}
            window.show_page("library")
            dialog = ScreenKeyboard(window, "Demo", 4096, language == "ru")
            try:
                dialog.resize(720, 440)
                dialog.show()
                for mode, symbol_page in (("ru", 0), ("en", 0), ("en", 1), ("en", 2)):
                    dialog.language = mode
                    dialog.symbol_page = symbol_page
                    dialog.render_keys()
                    app.processEvents()
                    rows = SYMBOLS[symbol_page - 1] if symbol_page else LAYOUTS[mode]
                    for chars, buttons in zip(rows, dialog.character_rows, strict=True):
                        assert [button.property("character") for button in buttons
                                if button.isVisible()] == list(chars)
                    for button in (dialog.backspace_button, dialog.space_button, dialog.enter_button):
                        assert button.isVisible()
                        assert button.width() >= 30
                        assert button.height() >= 40
                    assert dialog.backspace_button.text() == "⌫"
                    assert dialog.space_button.width() > dialog.period_button.width()
                    assert not dialog.grab().isNull()
                # A on the keyboard cannot bypass the modal acceptance guard.
                controller = window.controller
                with monkeypatch.context() as patch:
                    patch.setattr(controller, "active_target", lambda dialog=dialog: dialog)
                    patch.setattr(QApplication, "focusWidget", lambda dialog=dialog: dialog.enter_button)
                    controller.modal_focus_ready = False
                    controller.dispatch(dialog, "a")
                    assert dialog.isVisible()
                    patch.setattr(QApplication, "focusWidget", lambda dialog=dialog: dialog.backspace_button)
                    controller.dispatch(dialog, "a")
                    assert dialog.draft.text() == "Dem"
                    controller.dispatch(dialog, "b")
                    assert not dialog.isVisible()
            finally:
                dialog.close()
        assert not settings.value("ui/touch_controls", False, type=bool)
        assert not settings.value("ui/screen_keyboard", False, type=bool)
    finally:
        window.close()
        app.setPalette(original)
        app.processEvents()


def test_compact_brand_and_centered_navigation(window, monkeypatch):
    from PySide6.QtCore import QSize
    from PySide6.QtGui import QIcon
    from PySide6.QtSvg import QSvgRenderer

    from gameunfold.ui.branding import ASSETS, application_icon, brand_pixmap

    monkeypatch.setattr(window, "page_changed", lambda _index: None)
    window.show()
    window.resize(1280, 800)
    assert not application_icon().isNull()
    assert not window.windowIcon().isNull()
    for name in ("gameunfold.svg", "compact.svg"):
        assert QSvgRenderer(str(ASSETS / name)).isValid()
    # The square application icon contains the same paths as the transparent
    # monogram, not the previous box/controller illustration.
    from xml.etree import ElementTree

    namespace = {"svg": "http://www.w3.org/2000/svg"}
    compact_paths = ElementTree.parse(ASSETS / "compact.svg").findall(".//svg:path", namespace)
    app_paths = ElementTree.parse(ASSETS / "gameunfold.svg").findall(".//svg:path", namespace)
    assert len(compact_paths) == 4
    assert [path.attrib for path in compact_paths] == [path.attrib for path in app_paths]
    for theme in ("graphite", "paper"):
        window.theme.setCurrentIndex(window.theme.findData(theme))
        window.navigation_layout.setCurrentIndex(window.navigation_layout.findData("compact"))
        QApplication.processEvents()
        assert window.sidebar.width() == 64
        assert window.brand.isHidden()
        assert window.brand_mark.width() == 64
        assert not window.brand_mark.pixmap().isNull()
        assert window.navigation_delegate.compact
        window.show_page("library")
        window.nav.scrollToItem(window.nav.currentItem())
        QApplication.processEvents()
        for key in ("home", "library"):
            item = window.nav.item(window.nav_rows[key])
            rect = window.nav.visualItemRect(item)
            icon = window.navigation_delegate.icon_rect(rect, QSize(26, 26))
            assert icon.center() == rect.center()
            assert rect.contains(icon)
            assert rect.height() >= 44
            # Compare actual painted pixels against an icon-free row. Geometry
            # alone passed even when the previous delegate rendered no glyph.
            original = QIcon(item.icon())
            assert not original.isNull()
            viewport = window.nav.viewport()
            visible = viewport.rect().intersected(icon)
            assert visible == icon
            painted = viewport.grab(icon).toImage()
            item.setIcon(QIcon())
            QApplication.processEvents()
            blank = viewport.grab(icon).toImage()
            item.setIcon(original)
            QApplication.processEvents()
            assert painted.size() == blank.size()
            changed = sum(
                painted.pixel(x, y) != blank.pixel(x, y)
                for y in range(painted.height()) for x in range(painted.width())
            )
            assert changed >= 10, f"{theme}/{key}: compact glyph was not painted"
        assert not window.nav.grab().isNull()
        window.navigation_layout.setCurrentIndex(window.navigation_layout.findData("full"))
        QApplication.processEvents()
        assert not window.navigation_delegate.compact
        assert not window.brand.isHidden()
        assert window.brand.text() == "GameUnfold"
        assert window.brand_mark.width() == 52
        assert window.brand_mark.pixmap().toImage() == brand_pixmap(
            False, window.brand_mark.devicePixelRatioF(),
        ).toImage()
        assert window.current_page() == "library"
        assert not window.nav.currentItem().icon().isNull()


def test_cover_failure_keeps_previous_appid(window, isolated, monkeypatch):
    exe = isolated / "cover.exe"
    exe.write_bytes(b"MZ")
    page = window.library
    page.library.save("Cover", exe)
    window.show_page("library")
    game = page.selected()
    page.compatibility.set_mapping(game.prefix_key, 42)
    monkeypatch.setattr(QInputDialog, "getText", lambda *a, **kw: ("43", True))

    def unavailable(*args, **kwargs):
        raise TimeoutError("timeout")

    monkeypatch.setattr(page.cover_cache, "refresh_appid", unavailable)
    page.download_steam_cover()
    wait_idle(page)
    assert page.compatibility.mapping(game.prefix_key) == 42


def test_environment_edit_invalidates_remembered_trust(window, isolated, monkeypatch):
    from PySide6.QtWidgets import QDialog

    from gameunfold.library.environment import EnvironmentVariable
    from gameunfold.ui.environment import EnvironmentDialog

    exe = isolated / "trust.exe"
    exe.write_bytes(b"MZ")
    page = window.library
    page.library.save("Trust", exe)
    window.show_page("library")
    game = page.selected()
    key = "launch/trusted/" + game.prefix_key
    page.settings.setValue(key, "previous")
    monkeypatch.setattr(EnvironmentDialog, "exec", lambda self: QDialog.DialogCode.Rejected)
    page.edit_environment()
    assert page.settings.value(key) == "previous"

    def save(dialog):
        dialog.entries = (EnvironmentVariable("DXVK_HUD", "fps"),)
        return QDialog.DialogCode.Accepted

    monkeypatch.setattr(EnvironmentDialog, "exec", save)
    page.edit_environment()
    assert not page.settings.contains(key)
    assert page.environment.get(game.prefix_key) == (EnvironmentVariable("DXVK_HUD", "fps"),)


@pytest.mark.parametrize("kind", ["torrent", "magnet"])
@pytest.mark.parametrize("auto_start", [True, False])
def test_download_add_respects_auto_start(window, isolated, monkeypatch, kind, auto_start):
    from types import SimpleNamespace

    page = window.downloads
    calls = []
    rows = []
    value = "magnet:?xt=urn:btih:" + "a" * 40 if kind == "magnet" else str(isolated / "demo.torrent")

    def add(source, source_kind, destination):
        calls.append(("add", source, source_kind, destination))
        rows.append({
            "key": "demo", "name": "Demo", "folder": destination, "state": "paused",
            "progress": 0, "cached": False, "done": 0, "total": 100,
            "analysis_ready": False, "down": 0, "up": 0, "peers": 0, "seeds": 0,
            "eta": None, "error": "",
        })
        return "demo"

    def resume(key):
        calls.append(("resume", key))
        rows[0]["state"] = "downloading"

    page.engine = SimpleNamespace(add=add, resume=resume, poll=lambda: None,
                                  rows=lambda: rows, close=lambda: None)
    assert page.auto_start.isChecked()
    page.auto_start.setChecked(auto_start)
    monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *_: (value, ""))
    monkeypatch.setattr(QInputDialog, "getText", lambda *_: (value, True))
    monkeypatch.setattr(QFileDialog, "getExistingDirectory", lambda *_: str(isolated))
    try:
        page.add(kind)
        expected = [("add", value, kind, str(isolated))]
        if auto_start:
            expected.append(("resume", "demo"))
        assert calls == expected
        assert page.selected() == "demo"
        assert page.rows[0]["state"] == ("downloading" if auto_start else "paused")
    finally:
        page.engine = None


def test_cover_unavailable_preserves_mapping_and_localizes_status(window, isolated, monkeypatch):
    from gameunfold.library.covers import CoverUnavailable

    exe = isolated / "missing-cover.exe"
    exe.write_bytes(b"MZ")
    page = window.library
    page.library.save("Cover", exe)
    window.show_page("library")
    game = page.selected()
    page.compatibility.set_mapping(game.prefix_key, 42)
    window.language.setCurrentIndex(window.language.findData("ru"))
    monkeypatch.setattr(QInputDialog, "getText", lambda *a, **kw: ("43", True))

    def unavailable(*args, **kwargs):
        raise CoverUnavailable("Steam cover unavailable (HTTP 403/404)")

    monkeypatch.setattr(page.cover_cache, "refresh_appid", unavailable)
    page.download_steam_cover()
    wait_idle(page)
    assert page.compatibility.mapping(game.prefix_key) == 42
    assert "AppID 43" in page.status.text()
    assert "Прежняя обложка и связь не изменены" in page.status.text()
