from types import SimpleNamespace
from urllib.error import HTTPError

from PySide6.QtCore import QSettings
from PySide6.QtGui import QImage
from PySide6.QtWidgets import QApplication, QMessageBox

from gameunfold.library.covers import CoverCache, download_missing_covers, missing_cover_ids
from gameunfold.library.metadata import MetadataCache
from gameunfold.library.steam import scan_steam
from gameunfold.ui.library import LibraryPage


def test_missing_cover_plan(tmp_path):
    games = (
        SimpleNamespace(prefix_key="a", cover=None),
        SimpleNamespace(prefix_key="b", cover="/missing/custom.png"),
        SimpleNamespace(prefix_key="c", cover=None),
        SimpleNamespace(prefix_key="unlinked", cover=None),
    )
    steam = tuple(SimpleNamespace(app_id=key) for key in (42, 44, 45, 46))
    cache = CoverCache(tmp_path)
    cache.cached = lambda key, _lang: key in (43, 46)
    assert missing_cover_ids(
        games, steam, {"a": 42, "b": 41, "c": 43}, cache, "english",
        lambda game: game.app_id == 44,
    ) == (42, 45)


def test_bulk_partial_failure_and_cancel(tmp_path):
    cache = CoverCache(tmp_path)
    metadata = MetadataCache(tmp_path / "meta.db")
    calls = []
    progress = []

    def fetch(key, _lang, _normalize, cancel, **_kwargs):
        calls.append(key)
        assert not cancel()
        if key == 2:
            raise ValueError("bad image")

    cache.refresh_appid = fetch
    result = download_missing_covers(
        (1, 2, 1, 3, 4), "english", cache, metadata, None,
        lambda: len(progress) == 3, lambda *values: progress.append(values),
    )
    assert calls == [1, 2, 3]
    assert (result.downloaded, result.skipped, result.failures) == (2, 0, ((2, "bad image"),))
    assert result.cancelled and result.remaining == 1
    assert progress == [(1, 4), (2, 4), (3, 4)]


def test_bulk_cancel_during_download(tmp_path):
    cache = CoverCache(tmp_path)
    metadata = MetadataCache(tmp_path / "meta.db")
    calls = []
    progress = []
    state = {"cancelled": False}

    def fetch(key, _lang, _normalize, cancel, **_kwargs):
        calls.append(key)
        if key == 2:
            state["cancelled"] = True
            assert cancel()
            raise InterruptedError("Cancelled")

    cache.refresh_appid = fetch
    result = download_missing_covers(
        (1, 2, 3), "english", cache, metadata, None,
        lambda: state["cancelled"], lambda *values: progress.append(values),
    )
    assert calls == [1, 2]
    assert result.downloaded == 1 and result.remaining == 2
    assert result.cancelled and not result.failures
    assert progress == [(1, 3)]


def test_bulk_rate_limit_stops_requests(tmp_path):
    cache = CoverCache(tmp_path)
    metadata = MetadataCache(tmp_path / "meta.db")
    calls = []

    def fetch(key, *_args, **_kwargs):
        calls.append(key)
        raise HTTPError("https://example.invalid", 429, "Rate limited", {}, None)

    cache.refresh_appid = fetch
    result = download_missing_covers((1, 2), "english", cache, metadata, None)
    assert calls == [1] and len(result.failures) == 1 and result.remaining == 1
    assert not result.cancelled


def test_bulk_ui_confirmation_and_cached_steam_card(tmp_path, monkeypatch):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    app = QApplication.instance() or QApplication([])
    settings = QSettings(str(tmp_path / "settings.ini"), QSettings.Format.IniFormat)
    page = LibraryPage(settings, tmp_path / "library.db", lambda *_: None)
    steam = tmp_path / "steam"
    apps = steam / "steamapps"
    (apps / "common/Demo").mkdir(parents=True)
    (apps / "appmanifest_42.acf").write_text(
        '"AppState" { "appid" "42" "name" "Demo" "installdir" "Demo" "StateFlags" "4" }'
    )
    game, = scan_steam((steam,)).games
    page.steam_records.add(game)
    page.refresh()
    monkeypatch.setattr("gameunfold.ui.library.local_cover", lambda *_: None)
    page.populate()
    assert page.bulk_cover_button.isEnabled()
    assert page.bulk_cover_candidates("english") == (42,)
    monkeypatch.setattr(QMessageBox, "question", lambda *_: QMessageBox.StandardButton.No)
    page.download_bulk_covers()
    assert not page.busy and not page.cover_cache.root.exists()
    path = page.cover_cache.path(42, "english")
    path.parent.mkdir(parents=True)
    image = QImage(120, 180, QImage.Format.Format_RGB32)
    image.fill(0xff336699)
    assert image.save(str(path), "PNG")
    page.refresh()
    assert not page.list.item(0).icon().isNull()
    assert page.bulk_cover_candidates("english") == ()
    assert page.steam_records.list() == (game,)
    page.close()
    app.processEvents()
