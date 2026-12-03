import json
from urllib.error import HTTPError

import pytest

from gameunfold.library.compatibility import Compatibility, appid, fetch_summary, parse_summary


@pytest.mark.parametrize("value", ["0", "-1", "12/3", "1e3", "4294967296", ""])
def test_invalid_appid(value):
    with pytest.raises(ValueError):
        appid(value)


def test_mapping_persists_and_removes(tmp_path):
    store = Compatibility(tmp_path / "compat.sqlite3")
    store.set_mapping("a", "123")
    assert Compatibility(store.path).mapping("a") == 123
    assert store.mapping("b") is None
    store.set_mapping("a", None)
    assert store.mapping("a") is None


def test_summary_schema_and_bounds():
    assert parse_summary(b'{"tier":"gold","trendingTier":"platinum","total":23}') == {
        "tier": "gold", "trending": "platinum", "total": 23,
    }
    for raw in (
        b'{"tier":[],"total":1}', b'{"tier":"gold","total":true}',
        b'{"tier":"unknown","total":1}', b'{}', b'x' * 65537,
    ):
        with pytest.raises(ValueError):
            parse_summary(raw)


def test_cache_ttl_failure_and_missing(tmp_path):
    store = Compatibility(tmp_path / "compat.sqlite3")
    calls = []

    def fetch(value):
        calls.append(value)
        return {"tier": "gold", "trending": None, "total": 8}

    first = store.refresh(123, fetch=fetch, now=100)
    assert first["tier"] == "gold" and first["fetched"] == 100
    assert store.refresh(123, fetch=fetch, now=101) == first
    assert calls == [123]

    def fail(_):
        raise OSError("offline")

    with pytest.raises(OSError):
        store.refresh(123, fetch=fail, now=100000)
    assert store.cached(123) == first
    missing = store.refresh(123, fetch=lambda _: None, now=100001)
    assert missing["tier"] is None and missing["total"] is None


def test_http_request_only_appid():
    class Response:
        def __enter__(self):
            return self

        def __exit__(self, *_):
            pass

        def read(self, size):
            assert size == 65537
            return b'{"tier":"silver","total":2}'

    class Opener:
        def open(self, request, timeout):
            assert request.full_url == (
                "https://www.protondb.com/api/v1/reports/summaries/123.json"
            )
            assert request.data is None and timeout == 8
            return Response()

    assert fetch_summary("123", Opener())["tier"] == "silver"


def test_http_404_distinct_from_failure():
    class Opener:
        def open(self, request, timeout):
            raise HTTPError(request.full_url, 404, "missing", {}, None)

    assert fetch_summary(123, Opener()) is None


def test_observations_manual_verdict_and_retention(tmp_path):
    store = Compatibility(tmp_path / "compat.sqlite3")
    for i in range(52):
        store.record("a", "/runner", "/game.exe", "0000:01:00.0",
                     ("--foo", "a b"), True, False, "exit_zero", 0, i, 10)
    records = store.observations("a")
    assert len(records) == 50
    last = records[0]
    assert last["verdict"] == "unconfirmed" and last["outcome"] == "exit_zero"
    assert json.loads(last["arguments"]) == ["--foo", "a b"]
    assert last["gamemode"] == 1
    store.mark("a", last["id"], "works")
    assert store.observations("a")[0]["verdict"] == "works"
    with pytest.raises(ValueError):
        store.mark("b", last["id"], "fails")
    assert not store.observations("b")
