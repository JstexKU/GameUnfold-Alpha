from dataclasses import replace
from email.message import Message
from io import BytesIO
from urllib.error import HTTPError

import pytest
from PySide6.QtCore import QBuffer, QIODevice
from PySide6.QtGui import QImage

from gameunfold.library.covers import (
    MAX_DOWNLOAD,
    CoverCache,
    CoverUnavailable,
    fetch_cover,
    preferred_cover,
)
from gameunfold.library.local import Game
from gameunfold.ui.covers import normalize_cover

URL = "https://shared.akamai.steamstatic.com/steam/apps/42/header.jpg"


def png(width=600, height=400):
    image = QImage(width, height, QImage.Format.Format_RGB32)
    image.fill(0xff336699)
    output = QBuffer()
    output.open(QIODevice.OpenModeFlag.WriteOnly)
    assert image.save(output, "PNG")
    return bytes(output.data())


class Response(BytesIO):
    def __init__(self, data, mime, length=None):
        super().__init__(data)
        self.headers = Message()
        self.headers["Content-Type"] = mime
        if length is not None:
            self.headers["Content-Length"] = str(length)


class Opener:
    def __init__(self, data, mime="image/png", length=None):
        self.data, self.mime, self.length = data, mime, length

    def open(self, request, timeout):
        assert request.full_url == URL
        assert timeout == 8
        return Response(self.data, self.mime, self.length)


def test_fetch_and_normalize():
    original = png()
    data = fetch_cover(42, URL, opener=Opener(original, length=len(original)))
    result = normalize_cover(data)
    image = QImage.fromData(result, "PNG")
    assert (image.width(), image.height()) == (360, 240)


@pytest.mark.parametrize("data,mime,length", [
    (b"<html>", "text/html", None),
    (b"bad", "image/png", None),
    (b"bad", "image/png", MAX_DOWNLOAD + 1),
    (b"\x89PNG\r\n\x1a\n" + b"x" * MAX_DOWNLOAD, "image/png", None),
    (b"\x89PNG\r\n\x1a\n", "image/png", 100),
])
def test_bad_download_rejected(data, mime, length):
    with pytest.raises(ValueError):
        fetch_cover(42, URL, opener=Opener(data, mime, length))


def test_untrusted_and_cancelled_no_request():
    with pytest.raises(ValueError):
        fetch_cover(43, URL, opener=object())
    with pytest.raises(InterruptedError):
        fetch_cover(42, URL, lambda: True, opener=object())


def test_decoder_rejects_bad_and_oversized():
    with pytest.raises(ValueError):
        normalize_cover(b"\x89PNG\r\n\x1a\n" + b"bad")
    with pytest.raises(ValueError):
        normalize_cover(png(3000, 3000))


def test_cache_persistent_and_manual_priority(tmp_path):
    cache = CoverCache(tmp_path / "covers")
    game = Game(1, "Game", "/game.exe", None, False, False, "game-key", None)
    links = {"game-key": 42}
    assert preferred_cover(game, links, cache, "english") is None
    assert not cache.root.exists()
    path = cache.refresh(42, "english", URL, normalize_cover, fetch=lambda *_: png())
    before = path.read_bytes()
    assert preferred_cover(game, links, CoverCache(cache.root), "english") == path
    assert preferred_cover(game, links, cache, "russian") is None
    assert preferred_cover(game, {"game-key": 43}, cache, "english") is None
    manual = replace(game, cover="/missing/manual.png")
    assert preferred_cover(manual, links, cache, "english") == manual.cover
    with pytest.raises(ValueError):
        cache.refresh(42, "english", URL, normalize_cover, fetch=lambda *_: b"bad")
    assert path.read_bytes() == before
    assert list(cache.root.iterdir()) == [path]


def test_cache_symlink_ignored(tmp_path):
    cache = CoverCache(tmp_path)
    target = tmp_path / "original.png"
    target.write_bytes(normalize_cover(png()))
    path = cache.path(42, "english")
    path.symlink_to(target)
    assert cache.cached(42, "english") is None
    before = target.read_bytes()
    cache.refresh(42, "english", URL, normalize_cover, fetch=lambda *_: png(300, 300))
    assert not path.is_symlink()
    assert target.read_bytes() == before


def test_appid_cover_portrait_and_header_fallback(tmp_path):
    cache = CoverCache(tmp_path)
    calls = []

    def fetch(key, url, cancelled):
        calls.append(url)
        assert key == 42
        if "library_600x900" in url:
            raise HTTPError(url, 404, "Missing", {}, None)
        return png()

    path = cache.refresh_appid(42, "english", normalize_cover, header=URL, fetch=fetch)
    assert len(calls) == 4
    assert all("library_600x900" in url for url in calls[:3])
    assert calls[-1] == URL
    assert cache.cached(42, "english") == path
    path = cache.refresh_appid(42, "english", normalize_cover, fetch=lambda *_: png(600, 900))
    image = QImage(str(path))
    assert (image.width(), image.height()) == (360, 540)


def test_appid_cover_resolves_current_header_after_legacy_failure(tmp_path):
    cache = CoverCache(tmp_path)
    current = "https://shared.fastly.steamstatic.com/store_item_assets/steam/apps/42/" + "a" * 40 + "/header.jpg"
    calls = []

    def fetch(key, url, _cancelled):
        assert key == 42
        calls.append(url)
        if url != current:
            raise HTTPError(url, 404, "Missing", {}, None)
        return png()

    def resolve(key, locale):
        assert (key, locale) == (42, "english")
        return current

    path = cache.refresh_appid(42, "english", normalize_cover, resolve_header=resolve, fetch=fetch)
    assert calls[-1] == current
    assert len(calls) == 5
    before = path.read_bytes()
    with pytest.raises(CoverUnavailable):
        cache.refresh_appid(42, "english", normalize_cover, resolve_header=lambda *_: None, fetch=fetch)
    assert path.read_bytes() == before


def test_appid_cover_rejects_untrusted_resolved_header(tmp_path):
    cache = CoverCache(tmp_path)

    def fetch(_key, url, _cancelled):
        assert url.endswith(("library_600x900.jpg", "header.jpg"))
        assert "evil.example" not in url
        raise HTTPError(url, 403, "Forbidden", {}, None)

    with pytest.raises(CoverUnavailable):
        cache.refresh_appid(
            42, "english", normalize_cover, fetch=fetch,
            resolve_header=lambda *_: "https://evil.example/steam/apps/42/header.jpg",
        )
    assert not list(tmp_path.iterdir())
