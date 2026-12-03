import json
from dataclasses import replace
from io import BytesIO

import pytest

from gameunfold.library.compatibility import Compatibility
from gameunfold.library.local import Library
from gameunfold.library.metadata import (
    MAX_RESPONSE,
    MetadataCache,
    fetch_details,
    parse_details,
    parse_search,
    search,
)


def sample(**changes):
    data = {
        "steam_appid": 42, "type": "game", "name": "Example &amp; Game",
        "short_description": "<p>Example</p><script>hidden</script><p>game</p>",
        "developers": ["Studio"], "publishers": ["Publisher"],
        "genres": [{"description": "Action"}], "release_date": {"date": "2020"},
        "header_image": "https://shared.akamai.steamstatic.com/store_item_assets/steam/apps/42/"
                        + "a" * 40 + "/header.jpg?t=1",
    }
    data.update(changes)
    return json.dumps({"42": {"success": True, "data": data}}).encode()


def test_parse_plain_text():
    result = parse_details(sample(), 42, "english")
    assert result.title == "Example & Game"
    assert result.description == "Example game"
    assert result.developers == ("Studio",)
    assert result.genres == ("Action",)
    assert result.header.endswith("header.jpg?t=1")


@pytest.mark.parametrize("changes", [{"steam_appid": 43}, {"type": "dlc"}, {"name": ""}])
def test_wrong_entry_rejected(changes):
    with pytest.raises(ValueError):
        parse_details(sample(**changes), 42, "english")


@pytest.mark.parametrize("url", [
    "http://shared.akamai.steamstatic.com/steam/apps/42/header.jpg",
    "https://localhost/steam/apps/42/header.jpg",
    "https://shared.akamai.steamstatic.com@evil.example/steam/apps/42/header.jpg",
    "https://shared.akamai.steamstatic.com/steam/apps/43/header.jpg",
    "https://shared.akamai.steamstatic.com/steam/apps/42/../header.jpg",
    "https://shared.akamai.steamstatic.com/steam/apps/42/header.svg",
])
def test_untrusted_image_ignored(url):
    assert parse_details(sample(header_image=url), 42, "english").header is None


def test_response_limits_and_missing():
    with pytest.raises(ValueError, match="too large"):
        parse_details(b" " * (MAX_RESPONSE + 1), 42, "english")
    assert parse_details(b'{"42":{"success":false}}', 42, "english") is None


def test_explicit_request():
    class Opener:
        def open(self, request, timeout):
            assert request.full_url == (
                "https://store.steampowered.com/api/appdetails?appids=42&l=russian"
            )
            assert timeout == 8
            return BytesIO(sample())

    assert fetch_details(42, "russian", Opener()).language == "russian"


def test_cache_persists_offline_and_failure_preserves(tmp_path):
    path = tmp_path / "metadata.db"
    cache = MetadataCache(path)
    assert cache.cached(42) is None and not path.exists()
    result = parse_details(sample(), 42, "english")
    assert cache.refresh(42, fetch=lambda *_: result, now=10) == result

    def fail(*_):
        raise OSError("offline")

    assert cache.refresh(42, fetch=fail, now=11) == result
    with pytest.raises(OSError):
        cache.refresh(42, fetch=fail, force=True, now=12)
    assert cache.refresh(42, fetch=lambda *_: None, force=True, now=13) is None
    assert MetadataCache(path).cached(42) == (result, 10)
    russian = replace(result, language="russian", title="Игра")
    cache.refresh(42, "russian", fetch=lambda *_: russian, now=14)
    assert cache.cached(42, "russian") == (russian, 14)
    assert cache.cached(42) == (result, 10)
    assert cache.cached(43) is None


def test_invalid_language_and_wrong_cache_identity(tmp_path):
    cache = MetadataCache(tmp_path / "metadata.db")
    with pytest.raises(ValueError):
        cache.cached(42, "invalid")
    result = parse_details(sample(), 42, "english")
    with pytest.raises(ValueError):
        cache.refresh(43, fetch=lambda *_: result)
    assert not cache.path.exists()



def test_search_validates_and_deduplicates():
    raw = json.dumps({"items": [
        {"id": 42, "type": "app", "name": "Game &amp; More"},
        {"id": 42, "type": "app", "name": "Duplicate"},
        {"id": True, "type": "app", "name": "Invalid"},
        {"id": 43, "type": "bundle", "name": "Bundle"},
        {"id": 44, "type": "app", "name": ""},
        {"id": 45, "type": "app", "name": "Another"},
    ]}).encode()
    assert [(hit.appid, hit.title) for hit in parse_search(raw)] == [
        (42, "Game & More"), (45, "Another"),
    ]


def test_search_encodes_only_explicit_text():
    class Opener:
        def open(self, request, timeout):
            assert request.full_url == (
                "https://store.steampowered.com/api/storesearch/?term=Game+%26+More"
                "&l=russian&cc=US"
            )
            assert timeout == 8
            return BytesIO(b'{"items":[]}')

    assert search("Game & More", "russian", Opener()) == ()


@pytest.mark.parametrize("query", ["", "x", "x" * 201, "a\x00b", "a\nb"])
def test_invalid_search_does_not_send(query):
    with pytest.raises(ValueError):
        search(query, opener=object())


def test_link_preserves_game_and_checks_stale_mapping(tmp_path):
    exe = tmp_path / "game.exe"
    exe.write_bytes(b"MZ")
    library = Library(tmp_path / "library.db")
    library.save("My game", exe, mangohud=True)
    game, = library.list()
    compatibility = Compatibility(tmp_path / "compat.db")
    compatibility.confirm_mapping(library, game, None, 42)
    assert compatibility.mapping(game.prefix_key) == 42
    assert library.list() == [game]
    with pytest.raises(ValueError, match="AppID changed"):
        compatibility.confirm_mapping(library, game, None, 43)
    library.remove(game.id)
    with pytest.raises(ValueError, match="Game changed"):
        compatibility.confirm_mapping(library, game, 42, 43)
    assert compatibility.mapping(game.prefix_key) == 42


def test_details_retries_read_timeout_once():
    class SlowResponse(BytesIO):
        def read(self, *_):
            raise TimeoutError("read timed out")

    class Opener:
        calls = 0

        def open(self, _request, timeout):
            assert timeout == 8
            self.calls += 1
            return SlowResponse() if self.calls == 1 else BytesIO(sample())

    opener = Opener()
    assert fetch_details(42, opener=opener).appid == 42
    assert opener.calls == 2


def test_details_timeout_is_bounded():
    class Opener:
        calls = 0

        def open(self, _request, timeout):
            self.calls += 1
            raise TimeoutError("read timed out")

    opener = Opener()
    with pytest.raises(TimeoutError):
        fetch_details(42, opener=opener)
    assert opener.calls == 2
