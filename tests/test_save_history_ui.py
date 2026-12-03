import pytest
from PySide6.QtWidgets import QApplication

from gameunfold.storage.save_backups import BackupHistory, SnapshotInfo
from gameunfold.ui.save_history import SaveHistoryDialog


@pytest.fixture
def app(monkeypatch):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    return QApplication.instance() or QApplication([])


def test_history_dialog_plain_text_and_selection(app):
    valid = SnapshotInfo("first", "/save/<b>game</b>", 1_000_000_000, 42, 2)
    bad = SnapshotInfo("second", error="Invalid")
    dialog = SaveHistoryDialog(None, BackupHistory((valid, bad), False), False)
    dialog.show()
    app.processEvents()
    assert dialog.selected() == valid
    assert "<b>game</b>" in dialog.details.toPlainText()
    assert "Integrity not checked" in dialog.details.toPlainText()
    dialog.entries.setCurrentIndex(1)
    assert dialog.selected() == bad
    assert "invalid" in dialog.details.toPlainText()
    assert dialog.verify_button.isEnabled()
    dialog.close()
    assert not SaveHistoryDialog(None, BackupHistory((), False), True).verify_button.isEnabled()
