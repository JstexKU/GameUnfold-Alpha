"""Exercise the actual library page, modal review, confirmation and persistent repair."""
from dataclasses import replace

import pytest
from PySide6.QtCore import QSettings, QTimer
from PySide6.QtWidgets import QApplication, QFileDialog, QMessageBox

from gameunfold.library.environment import EnvironmentVariable
from gameunfold.ui.library import LibraryPage
from gameunfold.ui.library_health import LibraryHealthDialog


@pytest.mark.parametrize("decision", ["confirm", "cancel", "running", "stale"])
def test_library_page_repair_lifecycle(tmp_path, monkeypatch, decision):
    for variable, folder in (
        ("XDG_DATA_HOME", "data"), ("XDG_CONFIG_HOME", "config"),
        ("XDG_STATE_HOME", "state"), ("XDG_CACHE_HOME", "cache"),
    ):
        path = tmp_path / folder
        path.mkdir()
        monkeypatch.setenv(variable, str(path))
    app = QApplication.instance() or QApplication([])
    settings = QSettings(str(tmp_path / "settings.ini"), QSettings.Format.IniFormat)
    page = LibraryPage(settings, tmp_path / "library.sqlite3", lambda *_: None)
    old = tmp_path / "Old.exe"
    new = tmp_path / "New.exe"
    other = tmp_path / "Other.exe"
    for path in (old, new, other):
        path.write_bytes(b"MZfixture")
    game_id = page.library.save("A game", old, gamemode=True, mangohud=True,
                                gpu="auto", arguments="--fixture")
    page.library.save("Other game", other)
    game, unrelated = page.library.list()
    root = tmp_path / "prefixes"
    root.mkdir()
    cover = tmp_path / "cover.png"
    cover.write_bytes(b"fixture")
    page.library.set_prefix_root(game_id, root)
    page.library.set_cover(game.prefix_key, cover)
    page.library.set_favorite(game.prefix_key, True)
    page.library.record_session(game.prefix_key, 42, 100, tmp_path / "log")
    game, unrelated = page.library.list()
    entries = (EnvironmentVariable("DXVK_HUD", "fps"),)
    page.environment.save(page.library, game, (), entries)
    trust = "launch/trusted/" + game.prefix_key
    other_trust = "launch/trusted/" + unrelated.prefix_key
    settings.setValue(trust, "fixture")
    settings.setValue(other_trust, "other")
    settings.sync()
    old.unlink()
    page.refresh()
    page.show()
    original_exec = LibraryHealthDialog.exec
    observed = []

    def drive(dialog):
        def interact():
            observed.append(True)
            dialog.games.setCurrentRow(0)
            dialog.single.click()
            if decision == "running":
                page.active_key = lambda: game.prefix_key
            if decision == "stale":
                new.write_bytes(b"MZchanged")
            dialog.apply_button.click()
            if decision == "cancel":
                dialog.reject()

        QTimer.singleShot(0, interact)
        # Keep a bounded fallback even if the expected modal interaction fails.
        fallback = QTimer(dialog)
        fallback.setSingleShot(True)
        fallback.timeout.connect(dialog.reject)
        fallback.start(5000)
        return original_exec(dialog)

    monkeypatch.setattr(LibraryHealthDialog, "exec", drive)
    monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *_: (str(new), ""))
    monkeypatch.setattr(QMessageBox, "question", lambda *_: (
        QMessageBox.StandardButton.No if decision == "cancel" else QMessageBox.StandardButton.Yes
    ))
    page.health_button.click()
    assert observed
    current, other_current = page.library.list()
    assert other_current == unrelated
    assert settings.value(other_trust) == "other"
    assert page.environment.get(game.prefix_key) == entries
    if decision == "confirm":
        assert current == replace(game, executable=str(new))
        assert not settings.contains(trust)
        assert not QSettings(str(tmp_path / "settings.ini"), QSettings.Format.IniFormat).contains(trust)
    else:
        assert current == game
        if decision != "stale":
            assert settings.value(trust) == "fixture"
    assert new.exists() and other.exists() and cover.exists() and root.is_dir()
    page.close()
    app.processEvents()
