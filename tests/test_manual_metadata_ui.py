import pytest
from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QApplication, QDialog

from gameunfold.library.covers import CoverCache
from gameunfold.library.manual_metadata import LocalMetadata
from gameunfold.library.metadata import Metadata
from gameunfold.ui.library import LibraryPage
from gameunfold.ui.metadata import LocalMetadataDialog


@pytest.fixture
def app(monkeypatch):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    return QApplication.instance() or QApplication([])


def test_edit_reset_and_validation(app):
    dialog = LocalMetadataDialog(None, LocalMetadata(genres="Mine"),
                                 LocalMetadata(genres="Steam"), True)
    assert dialog.fields["genres"].placeholderText() == "Steam"
    assert dialog.fields["genres"].text() == "Mine"
    dialog.description.setPlainText("x" * 3001)
    dialog.validate()
    assert dialog.value is None and dialog.error.text()
    dialog.reset_fields()
    assert dialog.fields["genres"].text() == ""
    dialog.validate()
    assert dialog.result() == QDialog.DialogCode.Accepted
    assert dialog.value == LocalMetadata()



def test_library_cards_read_local_and_cached_fields_offline(app, tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    settings = QSettings(str(tmp_path / "settings.ini"), QSettings.Format.IniFormat)
    page = LibraryPage(settings, tmp_path / "library.db", lambda *_: None)
    page.cover_cache = CoverCache(tmp_path / "covers")
    exe = tmp_path / "game.exe"
    exe.write_bytes(b"MZ")
    page.library.save("Local title", exe)
    game, = page.library.list()
    page.compatibility.set_mapping(game.prefix_key, 42)
    remote = Metadata(42, "english", "Steam title", "Remote description", ("Studio",),
                      (), ("Action",), "2020", None)
    page.metadata.refresh(42, fetch=lambda *_: remote, now=1)
    page.manual_metadata.save(
        page.library, game, LocalMetadata(), LocalMetadata(genres="<b>Mine</b>"),
    )
    page.refresh()
    assert page.list.count() == 1
    item = page.list.item(0)
    assert "Local title" in item.text() and "<b>Mine</b>" in item.text()
    assert "&lt;b&gt;Mine&lt;/b&gt;" in item.toolTip()
    assert "Studio" in page.details.text()
    assert page.library.list() == [game]
    page.close()
    app.processEvents()
