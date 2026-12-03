from PySide6.QtWidgets import QApplication, QFileDialog, QInputDialog

from gameunfold.library.local import Library
from gameunfold.storage import profile_backup
from gameunfold.storage.paths import Paths
from gameunfold.ui import profile_backup as ui


def test_relocation_panel_review_and_stage(tmp_path, monkeypatch):
    app = QApplication.instance() or QApplication([])
    paths = Paths(*(tmp_path / name for name in ("config", "data", "cache", "state")))
    paths.prepare()
    old, new = tmp_path / "old", tmp_path / "new"
    old.mkdir()
    new.mkdir()
    for root in (old, new):
        (root / "Game.exe").write_bytes(b"MZ")
    Library(paths.data / "library.sqlite3").save("Game", old / "Game.exe")
    source, output = tmp_path / "backup", tmp_path / "relocated"
    profile_backup.create(paths, source)
    panel = ui.ProfileBackupPanel(paths, lambda _: None)
    panel.set_language(True)
    assert panel.relocate_button.text() == "Перенести пути к играм"
    monkeypatch.setattr(panel, "choose_source", lambda: source)
    monkeypatch.setattr(QInputDialog, "getText", lambda *a, **k: (str(old), True))
    monkeypatch.setattr(QFileDialog, "getExistingDirectory", lambda *a, **k: str(new))
    monkeypatch.setattr(ui, "run_operation", lambda task, *_: task())
    monkeypatch.setattr(panel, "choose_destination", lambda: output)
    monkeypatch.setattr(panel, "review_relocation", lambda _: False)
    panel.relocate_profile()
    assert not output.exists()
    monkeypatch.setattr(panel, "review_relocation", lambda _: True)
    panel.relocate_profile()
    assert Library(output / profile_backup.REQUIRED).list()[0].executable == str(new / "Game.exe")
    assert Library(paths.data / "library.sqlite3").list()[0].executable == str(old / "Game.exe")
    panel.close()
    app.processEvents()
