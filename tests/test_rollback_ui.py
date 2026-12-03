import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QMessageBox

from gameunfold.runners.rollback import RollbackPlan
from gameunfold.ui.rollback import RollbackHistoryDialog, confirm, value_text


@pytest.fixture
def app(monkeypatch):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    return QApplication.instance() or QApplication([])


def test_history_selection_and_status(app):
    rows = [
        {"id": index, "source": "library", "changed": 123, "setting": "gamemode",
         "previous": False, "proposed": True, "scene": "<b>scene</b>", "pairs": 3,
         "rolled_back": 124 if status == "restored" else None, "rollback_status": status}
        for index, status in enumerate(("review", "restored", "superseded", "legacy"), 1)
    ]
    dialog = RollbackHistoryDialog(None, rows, True)
    dialog.show()
    app.processEvents()
    assert dialog.review.isEnabled()
    assert "<b>scene</b>" in dialog.details.toPlainText()
    for index in (1, 2, 3):
        dialog.entries.setCurrentIndex(index)
        assert not dialog.review.isEnabled()
    dialog.entries.setCurrentIndex(0)
    assert dialog.selected() == rows[0]
    assert dialog.review.isEnabled()
    dialog.close()
    assert not RollbackHistoryDialog(None, [], False).review.isEnabled()


def test_confirmation_defaults_no_and_plain_text(app, monkeypatch):
    plan = RollbackPlan("library", 1, "key", "runner", "/b", None, "revision", "/a")
    def reject(box):
        assert box.defaultButton() == box.button(QMessageBox.StandardButton.No)
        assert box.textFormat() == Qt.TextFormat.PlainText
        assert "<b>Game</b>" in box.text() and "/a" in box.text()
        return QMessageBox.StandardButton.No
    monkeypatch.setattr(QMessageBox, "exec", reject)
    assert not confirm(None, "Rollback", "<b>Game</b>", plan, False)
    assert "inherited" in value_text("runner", None, False)
    assert "no saved row" in value_text("profile", None, False)
