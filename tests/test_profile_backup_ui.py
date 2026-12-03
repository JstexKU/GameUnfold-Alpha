from PySide6.QtCore import QSettings, QTimer
from PySide6.QtWidgets import QApplication, QDialog, QMessageBox

from gameunfold.storage.database import initialize
from gameunfold.storage.paths import Paths
from gameunfold.ui import profile_backup
from gameunfold.ui.app import Window
from gameunfold.ui.profile_backup import ProfileBackupPanel, ProfileProgress, ProfileTask


def test_profile_panel_actions(tmp_path, monkeypatch):
    app = QApplication.instance() or QApplication([])
    paths = Paths(*(tmp_path / name for name in ("config", "data", "cache", "state")))
    paths.prepare()
    initialize(paths.data / "library.sqlite3")
    backup = tmp_path / "backup"
    staged = tmp_path / "staged"
    calls = []
    panel = ProfileBackupPanel(paths, calls.append)
    panel.set_language(True)
    assert panel.export_button.text() == "Создать копию и выйти"
    monkeypatch.setattr(panel, "choose_destination", lambda: backup)
    monkeypatch.setattr(QMessageBox, "question", lambda *args: QMessageBox.StandardButton.No)
    panel.export_profile()
    assert not calls
    monkeypatch.setattr(QMessageBox, "question", lambda *args: QMessageBox.StandardButton.Yes)
    panel.export_profile()
    assert calls == [backup]
    assert not backup.exists()
    profile_backup.profile_backup.create(paths, backup)
    monkeypatch.setattr(panel, "choose_source", lambda: backup)
    monkeypatch.setattr(panel, "choose_destination", lambda: staged)
    results = []
    monkeypatch.setattr(profile_backup, "run_operation", lambda task, *_: results.append(task()))
    panel.verify_profile()
    panel.stage_profile()
    assert results == [1, 1]
    assert (staged / "data/library.sqlite3").exists()
    assert (paths.data / "library.sqlite3").exists()
    panel.close()
    app.processEvents()


def test_profile_worker_sanitizes_errors():
    app = QApplication.instance() or QApplication([])

    def fail():
        raise ValueError("private environment fixture")

    worker = ProfileTask(fail)
    worker.start()
    assert worker.wait(5000)
    assert worker.count is None
    success = ProfileTask(lambda: 3)
    success.start()
    assert success.wait(5000)
    assert success.count == 3
    app.processEvents()


def test_window_backup_panel_and_export_request(tmp_path, monkeypatch):
    app = QApplication.instance() or QApplication([])
    paths = Paths(*(tmp_path / name for name in ("config", "data", "cache", "state")))
    paths.prepare()
    database = paths.data / "library.sqlite3"
    initialize(database)
    settings = QSettings(str(paths.config / "settings.ini"), QSettings.Format.IniFormat)
    window = Window(settings, database, profile_paths=paths)
    assert window.profile_backup.export_button.isEnabled()
    window.language.setCurrentIndex(window.language.findData("ru"))
    assert window.profile_backup.verify_button.text() == "Проверить копию"
    target = tmp_path / "new"
    original_close = window.close
    monkeypatch.setattr(window, "close", lambda: False)
    window.request_profile_export(target)
    assert window.profile_export is None
    monkeypatch.setattr(window, "close", lambda: True)
    window.request_profile_export(target)
    assert window.profile_export == target
    assert not target.exists()
    window.profile_export = None
    original_close()
    window.deleteLater()
    app.processEvents()


def test_profile_progress_close_button_does_not_shadow_dialog_done():
    app = QApplication.instance() or QApplication([])
    dialog = ProfileProgress(lambda: 3, False)
    timed_out = []

    def timeout():
        timed_out.append(True)
        dialog.worker.wait()
        QDialog.done(dialog, QDialog.DialogCode.Rejected)

    timer = QTimer(dialog)
    timer.setSingleShot(True)
    timer.timeout.connect(timeout)
    timer.start(5000)
    # Poll from the GUI thread: a fast worker may finish before a test signal is connected.
    click_timer = QTimer(dialog)
    click_timer.setInterval(10)

    def click_when_ready():
        if dialog.close_button.isEnabled():
            click_timer.stop()
            dialog.close_button.click()

    click_timer.timeout.connect(click_when_ready)
    click_timer.start()
    assert callable(dialog.done)
    assert dialog.exec() == QDialog.DialogCode.Accepted
    timer.stop()
    click_timer.stop()
    assert not timed_out
    assert dialog.worker.wait(5000)
    assert dialog.worker.count == 3
    app.processEvents()
