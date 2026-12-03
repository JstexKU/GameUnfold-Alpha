"""Opt-in Steam store metadata; cached independently from local game settings."""
import json
import re
import sqlite3
import time
from contextlib import closing
from dataclasses import asdict, dataclass
from html.parser import HTMLParser
from http.client import HTTPException
from pathlib import Path
from urllib.error import URLError
from urllib.parse import urlencode, urlsplit
from urllib.request import ProxyHandler, Request, build_opener

from gameunfold.library.compatibility import NoRedirect, appid

BASE = "https://store.steampowered.com/api/appdetails"
SEARCH = "https://store.steampowered.com/api/storesearch/"
MAX_RESULTS = 20
MAX_RESPONSE = 1024 * 1024
TTL = 7 * 86400
LANGUAGES = ("english", "russian")
IMAGE_HOSTS = frozenset({
    "shared.akamai.steamstatic.com", "shared.fastly.steamstatic.com",
    "cdn.akamai.steamstatic.com", "cdn.cloudflare.steamstatic.com",
    "cdn.fastly.steamstatic.com", "store.akamai.steamstatic.com",
})


class PlainText(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts = []
        self.hidden = 0

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style"):
            self.hidden += 1
        elif tag in ("p", "br", "li", "div") and not self.hidden:
            self.parts.append(" ")

    def handle_endtag(self, tag):
        if tag in ("script", "style") and self.hidden:
            self.hidden -= 1
        elif tag in ("p", "li", "div") and not self.hidden:
            self.parts.append(" ")

    def handle_data(self, data):
        if not self.hidden:
            self.parts.append(data)


def plain(value, limit):
    if not isinstance(value, str):
        return ""
    parser = PlainText()
    parser.feed(value[:MAX_RESPONSE])
    parser.close()
    text = "".join(parser.parts)
    return " ".join("".join(
        char for char in text if ord(char) >= 32 and ord(char) != 127 or char.isspace()
    ).split())[:limit]


def names(value):
    if not isinstance(value, list):
        return ()
    return tuple(filter(None, (plain(item, 200) for item in value[:20])))


def language(value):
    if value not in LANGUAGES:
        raise ValueError("Unsupported metadata language")
    return value


def image_url(value, key):
    """Allow only known Steam CDN HTTPS assets for the requested app, not arbitrary URLs."""
    if not isinstance(value, str) or len(value) > 2048:
        return None
    try:
        url = urlsplit(value)
        if (url.scheme != "https" or url.netloc not in IMAGE_HOSTS
                or url.fragment or not re.fullmatch(
                    rf"/(?:store_item_assets/)?steam/apps/{key}/(?:[a-f0-9]{{40}}/)?"
                    r"(?:header|library_600x900|capsule_616x353)\.(?:jpg|jpeg|png)", url.path,
                ) or re.search(r"[\x00-\x20\x7f]", value)):
            return None
        return value
    except ValueError:
        return None


@dataclass(frozen=True)
class Metadata:
    appid: int
    language: str
    title: str
    description: str
    developers: tuple[str, ...]
    publishers: tuple[str, ...]
    genres: tuple[str, ...]
    release_date: str
    header: str | None


def parse_details(raw, value, locale):
    key, locale = appid(value), language(locale)
    if len(raw) > MAX_RESPONSE:
        raise ValueError("Steam metadata response too large")
    body = json.loads(raw)
    item = body.get(str(key)) if isinstance(body, dict) else None
    if not isinstance(item, dict):
        raise ValueError("Invalid Steam metadata response")  # noqa: TRY004 — malformed external JSON
    if item.get("success") is False:
        return None
    data = item.get("data")
    if item.get("success") is not True or not isinstance(data, dict):
        raise ValueError("Invalid Steam metadata response")
    if type(data.get("steam_appid")) is not int or data["steam_appid"] != key:
        raise ValueError("Steam AppID mismatch")
    if data.get("type") != "game":
        raise ValueError("Steam entry is not a game")
    title = plain(data.get("name"), 300)
    if not title:
        raise ValueError("Missing game title")
    genres = data.get("genres")
    release = data.get("release_date")
    return Metadata(
        key, locale, title, plain(data.get("short_description"), 3000),
        names(data.get("developers")), names(data.get("publishers")),
        names([item.get("description") for item in genres[:20] if isinstance(item, dict)])
        if isinstance(genres, list) else (),
        plain(release.get("date"), 100) if isinstance(release, dict) else "",
        image_url(data.get("header_image"), key),
    )


def read_response(opener, request):
    """Retry one transient timeout, never retry validation or HTTP status errors."""
    for attempt in range(2):
        try:
            with opener.open(request, timeout=8) as response:
                return response.read(MAX_RESPONSE + 1)
        except TimeoutError:
            if attempt:
                raise
        except URLError as error:
            if not isinstance(error.reason, TimeoutError):
                raise
            if attempt:
                raise TimeoutError("Steam request timed out") from error
        except HTTPException as error:
            raise OSError("Incomplete or invalid Steam HTTP response") from error
    raise TimeoutError("Steam request timed out")


def fetch_details(value, locale="english", opener=None):
    key, locale = appid(value), language(locale)
    # No account cookies, environment proxy credentials or redirects. Only public AppID and language.
    opener = opener or build_opener(ProxyHandler({}), NoRedirect())
    request = Request(BASE + "?" + urlencode({"appids": key, "l": locale}), headers={
        "User-Agent": "GameUnfold/0.0.27", "Accept": "application/json",
    })
    return parse_details(read_response(opener, request), key, locale)


@dataclass(frozen=True)
class SearchHit:
    appid: int
    title: str


def search_term(value):
    if not isinstance(value, str):
        raise TypeError("Search requires text")
    if len(value) > 200 or any(ord(char) < 32 or ord(char) == 127 for char in value):
        raise ValueError("Invalid search text")
    value = value.strip()
    if not 2 <= len(value) <= 200:
        raise ValueError("Search requires 2–200 characters")
    return value


def parse_search(raw):
    if len(raw) > MAX_RESPONSE:
        raise ValueError("Steam search response too large")
    body = json.loads(raw)
    items = body.get("items") if isinstance(body, dict) else None
    if not isinstance(items, list):
        raise ValueError("Invalid Steam search response")  # noqa: TRY004 — external JSON
    results = []
    seen = set()
    for item in items[:100]:
        if not isinstance(item, dict) or item.get("type") != "app":
            continue
        key = item.get("id")
        if type(key) is not int or not 1 <= key <= 4294967295 or key in seen:
            continue
        title = plain(item.get("name"), 300)
        if title:
            results.append(SearchHit(key, title))
            seen.add(key)
        if len(results) >= MAX_RESULTS:
            break
    return tuple(results)


def search(value, locale="english", opener=None):
    query, locale = search_term(value), language(locale)
    opener = opener or build_opener(ProxyHandler({}), NoRedirect())
    request = Request(SEARCH + "?" + urlencode({"term": query, "l": locale, "cc": "US"}),
                      headers={"User-Agent": "GameUnfold/0.0.27", "Accept": "application/json"})
    return parse_search(read_response(opener, request))


def decode_cached(raw, key, locale):
    """Treat malformed cached provider rows as misses, not trusted UI data."""
    if not isinstance(raw, str) or len(raw) > MAX_RESPONSE:
        return None
    try:
        payload = json.loads(raw)
        if (type(payload["appid"]) is not int or payload["appid"] != key
                or payload["language"] != locale):
            return None
        for field, limit in (("title", 300), ("description", 3000), ("release_date", 100)):
            value = payload[field]
            if not isinstance(value, str) or len(value) > limit:
                return None
            if any(ord(char) < 32 or ord(char) == 127 for char in value):
                return None
        if not payload["title"].strip():
            return None
        for field in ("developers", "publishers", "genres"):
            values = payload[field]
            if not isinstance(values, list) or len(values) > 20:
                return None
            if any(not isinstance(value, str) or len(value) > 200
                   or any(ord(char) < 32 or ord(char) == 127 for char in value)
                   for value in values):
                return None
            payload[field] = tuple(values)
        payload["header"] = image_url(payload["header"], key)
        return Metadata(**payload)
    except (ValueError, KeyError, TypeError, RecursionError):
        return None


class MetadataCache:
    def __init__(self, path):
        self.path = Path(path)

    def cached(self, value, locale="english"):
        key, locale = appid(value), language(locale)
        if not self.path.is_file():
            return None
        with closing(sqlite3.connect(self.path.resolve().as_uri() + "?mode=ro", uri=True)) as conn:
            if not conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='details'"
            ).fetchone():
                return None
            row = conn.execute(
                "SELECT payload,fetched FROM details WHERE appid=? AND language=?", (key, locale),
            ).fetchone()
        if row is None or type(row[1]) is not int or not 0 <= row[1] <= 253402214399:
            return None
        result = decode_cached(row[0], key, locale)
        return (result, row[1]) if result else None

    def catalog(self, values, locale):
        """Read only cached metadata for the requested IDs, in bounded SQL batches."""
        locale = language(locale)
        keys = sorted({appid(value) for value in values})
        if not keys or not self.path.is_file():
            return {}
        result = {}
        with closing(sqlite3.connect(self.path.resolve().as_uri() + "?mode=ro", uri=True)) as conn:
            if not conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='details'"
            ).fetchone():
                return {}
            for start in range(0, len(keys), 400):
                batch = keys[start:start + 400]
                placeholders = ",".join("?" for _ in batch)
                for key, raw in conn.execute(
                    f"SELECT appid,payload FROM details WHERE language=? AND appid IN ({placeholders})",
                    (locale, *batch),
                ):
                    item = decode_cached(raw, key, locale)
                    if item is not None:
                        result[key] = item
        return result

    def refresh(self, value, locale="english", *, fetch=fetch_details, now=None, force=False):
        key, locale = appid(value), language(locale)
        now = int(time.time()) if now is None else now
        cached = self.cached(key, locale)
        if cached and not force and 0 <= now - cached[1] < TTL:
            return cached[0]
        result = fetch(key, locale)
        # Missing or failed remote data never erases a previous successful cache entry.
        if result is None:
            return None
        if not isinstance(result, Metadata) or (result.appid, result.language) != (key, locale):
            raise ValueError("Invalid metadata result")
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(self.path)) as conn, conn:
            conn.execute("CREATE TABLE IF NOT EXISTS details "
                         "(appid INTEGER, language TEXT, payload TEXT NOT NULL, fetched INTEGER, "
                         "PRIMARY KEY(appid,language))")
            conn.execute(
                "INSERT INTO details VALUES(?,?,?,?) ON CONFLICT(appid,language) "
                "DO UPDATE SET payload=excluded.payload,fetched=excluded.fetched "
                "WHERE excluded.fetched>=details.fetched",
                (key, locale, json.dumps(asdict(result), ensure_ascii=False), now),
            )
        return result
