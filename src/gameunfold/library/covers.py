"""Bounded opt-in cover retrieval and atomic local thumbnail cache."""
import os
import sqlite3
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import ProxyHandler, Request, build_opener

from gameunfold.library.compatibility import NoRedirect, appid
from gameunfold.library.metadata import image_url, language

MAX_BULK_COVERS = 50
MAX_DOWNLOAD = 4 * 1024**2
MAX_THUMBNAIL = 2 * 1024**2
PNG = b"\x89PNG\r\n\x1a\n"
JPEG = b"\xff\xd8\xff"


def fetch_cover(key, url, cancelled=lambda: False, opener=None):
    key = appid(key)
    if image_url(url, key) is None:
        raise ValueError("Untrusted Steam image address")
    if cancelled():
        raise InterruptedError("Cover request cancelled")
    opener = opener or build_opener(ProxyHandler({}), NoRedirect())
    request = Request(url, headers={
        "User-Agent": "GameUnfold/0.0.27", "Accept": "image/jpeg,image/png",
    })
    deadline = time.monotonic() + 30
    with opener.open(request, timeout=8) as response:
        mime = response.headers.get_content_type()
        if mime not in ("image/jpeg", "image/png"):
            raise ValueError("Unsupported cover content type")
        length = response.headers.get("Content-Length")
        if length is not None and not 0 < int(length) <= MAX_DOWNLOAD:
            raise ValueError("Cover response too large or empty")
        data = bytearray()
        while True:
            if cancelled() or time.monotonic() >= deadline:
                raise InterruptedError("Cover request cancelled or timed out")
            chunk = response.read(min(65536, MAX_DOWNLOAD + 1 - len(data)))
            if not chunk:
                break
            data.extend(chunk)
            if len(data) > MAX_DOWNLOAD:
                raise ValueError("Cover response too large")
    if length is not None and len(data) != int(length):
        raise ValueError("Incomplete cover response")
    if not data.startswith(PNG if mime == "image/png" else JPEG):
        raise ValueError("Cover signature does not match content type")
    return bytes(data)


def thumbnail_size(data):
    if (len(data) < 33 or len(data) > MAX_THUMBNAIL or not data.startswith(PNG)
            or data[8:16] != b"\x00\x00\x00\x0dIHDR"):
        raise ValueError("Invalid normalized PNG thumbnail")
    width, height = (int.from_bytes(data[i:i + 4], "big") for i in (16, 20))
    if not 1 <= width <= 360 or not 1 <= height <= 540:
        raise ValueError("Invalid thumbnail dimensions")
    return width, height


class CoverUnavailable(ValueError):
    """All validated Steam artwork candidates were unavailable."""


class CoverCache:
    def __init__(self, root):
        self.root = Path(root)

    def path(self, key, locale):
        return self.root / f"{appid(key)}-{language(locale)}.png"

    def cached(self, key, locale):
        path = self.path(key, locale)
        try:
            if path.is_symlink() or not path.is_file() or path.stat().st_size > MAX_THUMBNAIL:
                return None
            with path.open("rb") as handle:
                thumbnail_size(handle.read(33))
        except (OSError, ValueError):
            return None
        return path

    def refresh_appid(self, key, locale, normalize, cancelled=lambda: False, *, header=None,
                      resolve_header=None, fetch=fetch_cover):
        key = appid(key)
        urls = [
            f"https://{host}/steam/apps/{key}/library_600x900.jpg"
            for host in ("shared.akamai.steamstatic.com", "shared.fastly.steamstatic.com",
                         "cdn.cloudflare.steamstatic.com")
        ]
        if header and image_url(header, key):
            urls.append(header)
        urls.append(f"https://shared.akamai.steamstatic.com/steam/apps/{key}/header.jpg")
        for url in dict.fromkeys(urls):
            try:
                return self.refresh(key, locale, url, normalize, cancelled, fetch=fetch)
            except HTTPError as error:
                if error.code not in (403, 404):
                    raise
        if resolve_header is not None:
            if cancelled():
                raise InterruptedError("Cover request cancelled")
            current = resolve_header(key, locale)
            if current and image_url(current, key) and current not in urls:
                try:
                    return self.refresh(key, locale, current, normalize, cancelled, fetch=fetch)
                except HTTPError as error:
                    if error.code not in (403, 404):
                        raise
        raise CoverUnavailable("Steam cover unavailable (HTTP 403/404)")

    def refresh(self, key, locale, url, normalize, cancelled=lambda: False, *, fetch=fetch_cover):
        path = self.path(key, locale)
        if image_url(url, appid(key)) is None:
            raise ValueError("Untrusted Steam image address")
        if cancelled():
            raise InterruptedError("Cover request cancelled")
        data = normalize(fetch(appid(key), url, cancelled))
        thumbnail_size(data)
        if cancelled():
            raise InterruptedError("Cover request cancelled")
        self.root.mkdir(mode=0o700, parents=True, exist_ok=True)
        temporary = None
        try:
            with tempfile.NamedTemporaryFile(dir=self.root, prefix=".cover-", delete=False) as out:
                temporary = Path(out.name)
                out.write(data)
                out.flush()
                os.fsync(out.fileno())
            if cancelled():
                raise InterruptedError("Cover request cancelled")
            os.replace(temporary, path)
        finally:
            if temporary is not None:
                temporary.unlink(missing_ok=True)
        return path


def preferred_cover(game, mappings, cache, locale):
    # Even a missing manual cover remains the user's choice; do not silently override it.
    if game.cover:
        return game.cover
    key = mappings.get(game.prefix_key)
    return cache.cached(key, locale) if key else None


@dataclass(frozen=True)
class BulkCoverResult:
    downloaded: int
    skipped: int
    failures: tuple[tuple[int, str], ...]
    remaining: int
    cancelled: bool


def missing_cover_ids(games, steam_games, mappings, cache, locale, local_available):
    """Plan explicit downloads, without network or changing any records."""
    keys = {appid(mappings[game.prefix_key]) for game in games
            if not game.cover and mappings.get(game.prefix_key)}
    for game in steam_games:
        key = appid(game.app_id)
        if not cache.cached(key, locale) and not local_available(game):
            keys.add(key)
    return tuple(key for key in sorted(keys) if not cache.cached(key, locale))


def download_missing_covers(keys, locale, cache, metadata, normalize,
                            cancelled=lambda: False, progress=lambda *_: None):
    """One bounded sequential batch; keep completed work and never modify game links."""
    keys = tuple(dict.fromkeys(appid(key) for key in keys))
    if len(keys) > MAX_BULK_COVERS:
        raise ValueError("Too many cover requests in one batch")
    locale = language(locale)
    downloaded = skipped = done = 0
    failures = []

    def resolve_header(key, lang):
        result = metadata.refresh(key, lang, force=True)
        return result.header if result else None

    for key in keys:
        if cancelled():
            break
        try:
            if cache.cached(key, locale):
                skipped += 1
            else:
                cached = metadata.cached(key, locale)
                cache.refresh_appid(key, locale, normalize, cancelled,
                                    header=cached[0].header if cached else None,
                                    resolve_header=resolve_header)
                downloaded += 1
        except InterruptedError as error:
            if cancelled():
                break
            failures.append((key, str(error)))
        except (OSError, ValueError, RuntimeError, sqlite3.Error) as error:
            failures.append((key, str(error)))
            if isinstance(error, HTTPError) and error.code == 429:
                done += 1
                progress(done, len(keys))
                break
        done += 1
        progress(done, len(keys))
    return BulkCoverResult(downloaded, skipped, tuple(failures), len(keys) - done, cancelled())
