"""Exercise actual public Steam Store and CDN through GameUnfold's opt-in APIs."""
import hashlib
import os
import sys
from pathlib import Path
from urllib.error import HTTPError

from PySide6.QtGui import QImage

from gameunfold.library.covers import CoverCache, fetch_cover, thumbnail_size
from gameunfold.library.metadata import MetadataCache, image_url, search
from gameunfold.library.steam import scan_steam
from gameunfold.library.steam_records import SteamRecords
from gameunfold.ui.covers import normalize_cover

root = Path(sys.argv[1]).resolve()
assert root.is_dir() and os.geteuid() != 0
assert not tuple(root.iterdir())
metadata = MetadataCache(root / "metadata.sqlite3")
covers = CoverCache(root / "covers")
key = 620  # Public, long-established Portal 2 AppID; no Steam account needed.
hits = search("Portal 2", "english")
assert any(hit.appid == key for hit in hits), hits
print("PASS: live Steam Store search found AppID 620", flush=True)

for locale in ("english", "russian"):
    details = metadata.refresh(key, locale, force=True)
    assert details is not None and details.appid == key and details.language == locale
    assert details.title and details.description
    assert details.header and image_url(details.header, key)
    assert metadata.cached(key, locale)[0] == details
    print(f"PASS: live Store metadata {locale}: {details.title}", flush=True)


def no_network(*_args, **_kwargs):
    raise AssertionError("Fresh cache unexpectedly requested network")


assert metadata.refresh(key, "english", fetch=no_network) == metadata.cached(key, "english")[0]
assert metadata.refresh(key, "russian", fetch=no_network) == metadata.cached(key, "russian")[0]
assert set(metadata.catalog((key,), "english")) == {key}

# Import a disposable manifest, never read the runner's actual Steam data.
steam = root / "steam"
manifest = steam / "steamapps/appmanifest_620.acf"
(manifest.parent / "common/Portal 2").mkdir(parents=True)
manifest.write_text(
    '"AppState" { "appid" "620" "name" "Portal 2" "installdir" "Portal 2" "StateFlags" "4" }'
)
before = hashlib.sha256(manifest.read_bytes()).hexdigest()
report = scan_steam((steam,))
assert not report.issues and not report.limited
game, = report.games
assert game.app_id == key
records = SteamRecords(root / "steam.sqlite3")
assert records.add(game) and records.list() == (game,)
assert not records.add(game)


def trace_fetch(app_id, url, cancel):
    print("CDN candidate:", url, flush=True)
    try:
        data = fetch_cover(app_id, url, cancel)
    except HTTPError as error:
        print("CDN HTTP status:", error.code, flush=True)
        raise
    print("CDN bytes:", len(data), flush=True)
    return data


def resolve_header(app_id, locale):
    details = metadata.refresh(app_id, locale, force=True)
    return details.header if details else None


assert covers.cached(key, "english") is None
path = covers.refresh_appid(
    key, "english", normalize_cover, header=metadata.cached(key, "english")[0].header,
    resolve_header=resolve_header, fetch=trace_fetch,
)
assert covers.cached(key, "english") == path
width, height = thumbnail_size(path.read_bytes())
image = QImage(str(path))
assert not image.isNull() and (image.width(), image.height()) == (width, height)
print(f"PASS: live CDN artwork decoded to {width}x{height} PNG", flush=True)
saved = path.read_bytes()
# Cancellation preserves an existing valid cover; no request is made.
try:
    covers.refresh_appid(key, "english", normalize_cover, lambda: True, fetch=no_network)
except InterruptedError:
    pass
else:
    raise AssertionError("Cancelled request unexpectedly completed")
assert path.read_bytes() == saved
assert hashlib.sha256(manifest.read_bytes()).hexdigest() == before
assert records.list() == (game,)
assert not (steam / "steamapps/compatdata").exists()
assert not tuple(covers.root.glob(".cover-*"))
print("PASS: live Steam search, localized metadata and CDN cover acceptance")
