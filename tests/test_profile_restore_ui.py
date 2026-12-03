from PySide6.QtWidgets import QApplication, QMessageBox

from gameunfold.storage import profile_backup
from gameunfold.storage.database import initialize
from gameunfold.storage.paths import Paths
from gameunfold.ui import profile_backup as ui


def test_restore_requires_review_and_confirmation(tmp_path, monkeypatch):
    app = QApplication.instance() or QApplication([])
    paths = Paths(*(tmp_path / name for name in ("config", "data", "cache", "state")))
    paths.prepare()
    initialize(paths.data / "library.sqlite3")
    source, safety = tmp_path / "backup", tmp_path / "safety"
    profile_backup.create(paths, source)
    calls = []
    panel = ui.ProfileBackupPanel(paths, lambda _: None, request_restore=lambda *args: calls.append(args))
    panel.set_language(True)
    assert panel.restore_button.text() == "Восстановить профиль и выйти"
    monkeypatch.setattr(panel, "choose_source", lambda: source)
    monkeypatch.setattr(panel, "choose_destination", lambda: safety)
    monkeypatch.setattr(ui, "run_operation", lambda task, *_: task())
    monkeypatch.setattr(QMessageBox, "question", lambda *args: QMessageBox.StandardButton.No)
    panel.restore_profile()
    assert not calls
    monkeypatch.setattr(QMessageBox, "question", lambda *args: QMessageBox.StandardButton.Yes)
    panel.restore_profile()
    assert len(calls) == 1 and calls[0][:2] == (source, safety)
    assert len(calls[0][2]) == 64
    assert not safety.exists()
    panel.close()
    app.processEvents()
