import json
import struct
import sys
import time
from types import SimpleNamespace

import pytest
from PySide6.QtCore import QSettings
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QFileDialog, QInputDialog, QMessageBox

from gameunfold.downloads.analysis import scan
from gameunfold.downloads.installers import MSI_CLSID
from gameunfold.graphics.simulation import NVIDIA
from gameunfold.library.installed import adopt, list_installations, scan_roots
from gameunfold.library.local import Library
from gameunfold.runners.install import install, make_request, verify
from gameunfold.runners.launch import build_launch
from gameunfold.runners.prefix import Prefix
from gameunfold.runners.proton import Proton
from gameunfold.ui import analysis as analysis_ui
from gameunfold.ui.app import Window


@pytest.fixture
def setup(tmp_path, monkeypatch):
    root = tmp_path / "source"
    root.mkdir()
    source = root / "setup.exe"
    data = bytearray(512)
    data[:2] = b"MZ"
    struct.pack_into("<I", data, 60, 128)
    data[128:132] = b"PE\0\0"
    struct.pack_into("<H", data, 132, 0x8664)
    struct.pack_into("<HHH", data, 148, 0xF0, 2, 0x20B)
    source.write_bytes(data)
    runner = tmp_path / "runner"
    (runner / "files/bin").mkdir(parents=True)
    (runner / "files/bin/wine").touch()
    (runner / "proton").touch()
    (runner / "proton").chmod(0o700)
    storage = tmp_path / "games"
    storage.mkdir()
    umu = tmp_path / "umu-run"
    umu.write_text(
        f"#!{sys.executable}\n"
        "import json, os, pathlib, sys, time\n"
        "prefix = pathlib.Path(os.environ['WINEPREFIX'])\n"
        "target = prefix / 'drive_c/Games/Demo'\n"
        "target.mkdir(parents=True)\n"
        "(target / 'payload.txt').write_text('installed fixture')\n"
        "(prefix / 'argv.json').write_text(json.dumps(sys.argv[1:]))\n"
        "print('fixture installer', flush=True)\n"
        "control = pathlib.Path(__file__).with_name('fixture-control.json')\n"
        "settings = json.loads(control.read_text()) if control.is_file() else {}\n"
        "time.sleep(settings.get('sleep', 0))\n"
        "sys.exit(settings.get('exit', 0))\n"
    )
    umu.chmod(0o700)
    monkeypatch.setenv("PATH", str(tmp_path))
    return source, runner, storage, tmp_path / "state", tmp_path / "managed"


def request_for(setup):
    source, runner, storage, *_ = setup
    plan, = scan(source.parent).plans
    return make_request(source.parent, plan, runner, storage)


def run(setup, request, cancelled=lambda: False, started=lambda _: None):
    return install(request, setup[3], setup[4], (NVIDIA,), "auto", cancelled, started)


def test_install_receipt_and_new_prefix(setup):
    request = request_for(setup)
    original = setup[0].read_bytes()
    first = run(setup, request)
    second = run(setup, request)
    assert first.status == second.status == "exit_zero"
    assert first.key != second.key
    assert first.prefix.parent.parent.name == first.key
    assert (first.prefix.parent / "runner.txt").read_text() == str(setup[1])
    assert first.roots == (first.prefix / "drive_c/Games",)
    assert (first.roots[0] / "Demo/payload.txt").read_text() == "installed fixture"
    assert json.loads((first.prefix / "argv.json").read_text()) == [str(setup[0])]
    record = json.loads(first.receipt.read_text())
    assert record["prefix_root"] == str(setup[2])
    assert record["key"] == first.key and record["status"] == "exit_zero"
    assert first.receipt.stat().st_mode & 0o777 == 0o600
    assert first.log.stat().st_mode & 0o777 == 0o600
    assert json.loads(first.report.read_text())["outcome"] == "exit_zero"
    assert setup[0].read_bytes() == original


def test_failed_install_preserves_prefix(setup):
    (setup[0].parent.parent / "fixture-control.json").write_text(json.dumps({"exit": 7}))
    result = run(setup, request_for(setup))
    assert result.status == "failed" and result.exit_code == 7
    assert result.prefix.is_dir() and not result.roots
    assert json.loads(result.receipt.read_text())["status"] == "failed"
    assert json.loads(result.report.read_text())["outcome"] == "failure"


def test_cancelled_install_preserves_prefix(setup):
    (setup[0].parent.parent / "fixture-control.json").write_text(json.dumps({"sleep": 60}))
    pids = []
    result = run(setup, request_for(setup), lambda: bool(pids), pids.append)
    assert pids and result.status == "cancelled"
    assert result.prefix.is_dir() and not result.roots
    assert json.loads(result.report.read_text())["outcome"] == "cancelled"


def test_reject_changed_source(setup):
    request = request_for(setup)
    with setup[0].open("ab") as handle:
        handle.write(b"changed")
    with pytest.raises(ValueError, match="changed"):
        run(setup, request)
    assert not list(setup[2].iterdir())


def test_reject_new_missing_component(setup):
    request = request_for(setup)
    (setup[0].parent / "setup-2.bin").write_bytes(b"data")
    with pytest.raises(ValueError, match="components"):
        verify(request, lambda: False)


def test_cancel_before_creation(setup):
    with pytest.raises(InterruptedError):
        run(setup, request_for(setup), lambda: True)
    assert not list(setup[2].iterdir())


def msi_fixture(source):
    data = bytearray(1024)
    data[:8] = bytes.fromhex("d0cf11e0a1b11ae1")
    struct.pack_into("<HHH", data, 26, 3, 0xFFFE, 9)
    data[512 + 66] = 5
    data[512 + 80:512 + 96] = MSI_CLSID
    source.write_bytes(data)


def test_msi_command_and_receipt(setup):
    source, runner, storage, *_ = setup
    source.unlink()
    source = source.with_suffix(".msi")
    msi_fixture(source)
    plan, = scan(source.parent).plans
    request = make_request(source.parent, plan, runner, storage)
    result = run(setup, request)
    assert result.status == "exit_zero"
    args = json.loads((result.prefix / "argv.json").read_text())
    assert args == [r"C:\windows\system32\msiexec.exe", "/i", "Z:" + str(source).replace("/", "\\")]


def test_msi_cannot_use_test_prefix(setup):
    source, runner, storage, *_ = setup
    source = source.with_suffix(".msi")
    msi_fixture(source)
    with pytest.raises(ValueError, match="dedicated prefix"):
        build_launch(source, runner, storage, (NVIDIA,), installer_msi=True)


def test_refuse_source_as_destination(setup):
    source, runner, *_ = setup
    plan, = scan(source.parent).plans
    with pytest.raises(ValueError, match="outside"):
        make_request(source.parent, plan, runner, source.parent)


def test_symlink_source_rejected(setup):
    source, runner, storage, *_ = setup
    plan, = scan(source.parent).plans
    target = source.parent / "real.exe"
    source.rename(target)
    source.symlink_to(target)
    with pytest.raises(ValueError, match="symbolic link"):
        make_request(source.parent, plan, runner, storage)


def test_reject_unconfirmed_msi(setup):
    source, runner, storage, *_ = setup
    source.unlink()
    source = source.with_suffix(".msi")
    source.write_bytes(bytes.fromhex("d0cf11e0a1b11ae1"))
    plan, = scan(source.parent).plans
    with pytest.raises(ValueError, match="signature"):
        make_request(source.parent, plan, runner, storage)


def test_install_button_confirmation_and_worker(setup, tmp_path, monkeypatch):
    source, runner, storage, state, _ = setup
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "xdg-data"))
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "xdg-state"))
    app = QApplication.instance() or QApplication([])
    settings = QSettings(str(tmp_path / "settings.ini"), QSettings.Format.IniFormat)
    window = Window(settings, tmp_path / "library.sqlite3")
    page = window.analysis
    page.install_state = state
    page.accept_result(scan(source.parent))
    monkeypatch.setattr(
        analysis_ui, "discover", lambda *_: [Proton("Fixture Proton", runner, "custom")],
    )
    monkeypatch.setattr(analysis_ui, "discover_hardware", lambda: SimpleNamespace(gpus=(NVIDIA,)))
    monkeypatch.setattr(QInputDialog, "getItem", lambda *args: (args[3][0], True))
    monkeypatch.setattr(QFileDialog, "getExistingDirectory", lambda *_: str(storage))
    monkeypatch.setattr(QMessageBox, "question", lambda *_: QMessageBox.StandardButton.No)
    assert page.install_button.isEnabled()
    page.install_button.click()
    assert not page.busy and not list(storage.iterdir())
    monkeypatch.setattr(QMessageBox, "question", lambda *_: QMessageBox.StandardButton.Yes)
    page.install_button.click()
    try:
        # Native runtime jobs share the self-hosted runner's CPU and disk.
        deadline = time.monotonic() + 45
        while page.busy and time.monotonic() < deadline:
            QTest.qWait(20)
        assert not page.busy, "Installer worker did not finish within 45 seconds"
        assert page.install_result.status == "exit_zero"
        assert page.history.count() == 2
        assert page.install_result.receipt.is_file()
        assert page.receipts_button.isEnabled()
        assert not page.cancel_button.isEnabled()
    finally:
        window.close()
        app.processEvents()


def installed_game(setup):
    result = run(setup, request_for(setup))
    game = result.prefix / "drive_c/Games/Demo/Demo.exe"
    game.write_bytes(setup[0].read_bytes())
    return result, game


def test_adopt_original_prefix_and_runner(setup, tmp_path):
    result, executable = installed_game(setup)
    library = Library(tmp_path / "library.sqlite3")
    (result.prefix / "user.reg").write_text("fixture registry")
    records = list_installations(setup[3])
    assert len(records) == 1 and records[0].key == result.key
    assert scan_roots(setup[3], result.key) == result.roots
    game_id = adopt(library, setup[3], result.key, executable, "Demo", setup[4])
    game, = Library(library.path).list()
    assert game.id == game_id and game.prefix_key == result.key
    assert game.prefix_root == str(setup[2]) and game.runner == str(setup[1])
    manager = Prefix(setup[2], game.prefix_key)
    assert manager.prepare(executable, setup[1], tmp_path / "legacy") == result.prefix
    assert (manager.path / "user.reg").read_text() == "fixture registry"
    assert not manager.snapshots()
    with pytest.raises(ValueError, match="already"):
        adopt(library, setup[3], result.key, executable, "Duplicate", setup[4])


def test_adopt_reject_outside_helper_and_symlink(setup, tmp_path):
    result, executable = installed_game(setup)
    library = Library(tmp_path / "library.sqlite3")
    outside = tmp_path / "Outside.exe"
    outside.write_bytes(executable.read_bytes())
    helper = executable.with_name("CrashReportClient.exe")
    helper.write_bytes(executable.read_bytes())
    link = executable.with_name("Link.exe")
    link.symlink_to(outside)
    for invalid in (outside, helper, link):
        with pytest.raises(ValueError):
            adopt(library, setup[3], result.key, invalid, "Demo", setup[4])
    assert not library.list()


def test_failed_receipt_not_adoptable(setup, tmp_path):
    (setup[0].parent.parent / "fixture-control.json").write_text(json.dumps({"exit": 7}))
    result = run(setup, request_for(setup))
    assert not list_installations(setup[3])
    with pytest.raises(ValueError, match="did not complete"):
        adopt(Library(tmp_path / "db"), setup[3], result.key,
              result.prefix / "drive_c/Games/Demo/Demo.exe", "Demo", setup[4])


def test_reopen_and_import_after_restart(setup, tmp_path, monkeypatch):
    result, executable = installed_game(setup)
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "xdg-data"))
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "xdg-state"))
    app = QApplication.instance() or QApplication([])
    settings = QSettings(str(tmp_path / "settings.ini"), QSettings.Format.IniFormat)
    window = Window(settings, tmp_path / "library.sqlite3")
    page = window.analysis
    page.install_state = setup[3]
    page.update_install_controls()
    monkeypatch.setattr(QInputDialog, "getItem", lambda *args: (args[3][0], True))
    monkeypatch.setattr(QInputDialog, "getText", lambda *a, **kw: ("Demo", True))
    monkeypatch.setattr(QMessageBox, "question", lambda *_: QMessageBox.StandardButton.Yes)
    try:
        assert page.reopen_button.isEnabled()
        page.reopen_button.click()
        deadline = time.monotonic() + 15
        while page.busy and time.monotonic() < deadline:
            QTest.qWait(20)
        assert not page.busy
        assert page.import_button.isEnabled()
        page.import_button.click()
        game, = window.library.library.list()
        assert game.prefix_key == result.key and game.executable == str(executable)
        assert window.current_page() == "library"
    finally:
        window.close()
        app.processEvents()


def test_receipt_callback_error_finalizes_installation(setup):
    def fail(_receipt):
        raise RuntimeError("receipt callback failed")

    result = install(request_for(setup), setup[3], setup[4], (NVIDIA,), "auto",
                     lambda: False, lambda _: None, on_receipt=fail)
    assert result.status == "error"
    assert not result.prefix.exists()
    assert json.loads(result.receipt.read_text())["status"] == "error"
    assert "receipt callback failed" in result.error


def test_install_cancel_after_receipt_before_launch(setup):
    receipts = []
    started = []
    result = install(request_for(setup), setup[3], setup[4], (NVIDIA,), "auto",
                     lambda: bool(receipts), started.append, on_receipt=receipts.append)
    assert result.status == "cancelled"
    assert not started and not result.prefix.exists()
    assert json.loads(result.receipt.read_text())["status"] == "cancelled"


def test_install_rejects_symlink_state(setup):
    outside = setup[3].with_name("outside-state")
    outside.mkdir()
    setup[3].symlink_to(outside, target_is_directory=True)
    with pytest.raises(ValueError, match="Invalid managed directory"):
        run(setup, request_for(setup))
    assert not list(outside.iterdir())


def test_install_changed_gpu_preference_requires_review(setup, tmp_path, monkeypatch):
    source, runner, storage, state, _ = setup
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "xdg-data"))
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "xdg-state"))
    app = QApplication.instance() or QApplication([])
    settings = QSettings(str(tmp_path / "settings.ini"), QSettings.Format.IniFormat)
    window = Window(settings, tmp_path / "library.sqlite3")
    page = window.analysis
    page.install_state = state
    page.accept_result(scan(source.parent))
    monkeypatch.setattr(analysis_ui, "discover", lambda *_: [Proton("Fixture", runner, "custom")])
    monkeypatch.setattr(analysis_ui, "discover_hardware", lambda: SimpleNamespace(gpus=(NVIDIA,)))
    monkeypatch.setattr(QInputDialog, "getItem", lambda *args: (args[3][0], True))
    monkeypatch.setattr(QFileDialog, "getExistingDirectory", lambda *_: str(storage))

    def confirm(*_):
        settings.setValue("graphics/preferred", "system")
        return QMessageBox.StandardButton.Yes

    monkeypatch.setattr(QMessageBox, "question", confirm)
    try:
        page.choose_install()
        assert not page.busy
        assert not list(storage.iterdir())
        assert not state.exists()
    finally:
        window.close()
        app.processEvents()


def test_installation_keeps_program_files_selected_after_runtime_scans(setup, tmp_path):
    from gameunfold.runners.install import installed_roots

    app = QApplication.instance() or QApplication([])
    result = run(setup, request_for(setup))
    drive = result.prefix / "drive_c"
    apps = drive / "Program Files (x86)"
    vr = drive / "vrclient"
    other = drive / "openxr"
    for folder in (apps, vr, other):
        folder.mkdir()
    (apps / "Demo.exe").write_bytes(setup[0].read_bytes())
    (vr / "VRGame.exe").write_bytes(setup[0].read_bytes())
    roots = installed_roots(result.prefix)
    assert roots[0] == apps
    assert {vr, other} <= set(roots)
    window = Window(QSettings(str(tmp_path / "settings.ini"), QSettings.Format.IniFormat))
    page = window.analysis
    page.install_finished(SimpleNamespace(
        status="exit_zero", error="", receipt=result.receipt, exit_code=0, roots=roots,
    ))
    for root in roots:
        page.accept_result(scan(root))
    assert page.history.currentItem().text() == str(apps)
    reports = {item.root: item for item in page.results}
    assert [item.path for item in reports[str(vr)].candidates] == ["VRGame.exe"]
    window.close()
    app.processEvents()
