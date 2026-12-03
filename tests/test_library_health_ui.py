from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QApplication, QMessageBox, QWidget

from gameunfold.library import health
from gameunfold.library.local import Library
from gameunfold.ui.library_health import LibraryHealthDialog


def test_health_filter_individual_review_and_confirmation(tmp_path, monkeypatch):
    app = QApplication.instance() or QApplication([])
    page = QWidget()
    page.tr_text = lambda en, ru: ru
    page.library = Library(tmp_path / "library.sqlite3")
    page.settings = QSettings(str(tmp_path / "settings.ini"), QSettings.Format.IniFormat)
    old = tmp_path / "Old.exe"
    old.write_bytes(b"MZ")
    page.library.save("Missing", old)
    game = page.library.list()[0]
    old.unlink()
    new = tmp_path / "New.exe"
    new.write_bytes(b"MZ")
    dialog = LibraryHealthDialog(page, health.review(page.library))
    dialog.problems.setChecked(True)
    assert dialog.games.count() == 1
    assert dialog.single.isEnabled()
    dialog.update_review(individual=(game.prefix_key, str(new)))
    assert dialog.apply_button.isEnabled()
    assert str(new) in dialog.report.toPlainText()
    monkeypatch.setattr(QMessageBox, "question", lambda *args: QMessageBox.StandardButton.No)
    dialog.confirm()
    assert dialog.result() == 0
    monkeypatch.setattr(QMessageBox, "question", lambda *args: QMessageBox.StandardButton.Yes)
    dialog.confirm()
    assert dialog.result() == 1
    assert page.library.list()[0].executable == str(old)
    dialog.close()
    page.close()
    app.processEvents()
