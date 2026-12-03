"""Local cache cover reads, including legacy and nested Steam layouts."""
from pathlib import Path

from gameunfold.library.steam import SteamGame
from gameunfold.library.steam_covers import local_cover

JPEG = b"\xff\xd8\xffexample"


def game(root):
    return SteamGame(100, "Demo", Path(root) / "demo", Path(root))


def test_legacy_cover(tmp_path):
    cache = tmp_path / "appcache/librarycache"
    cache.mkdir(parents=True)
    path = cache / "100_library_600x900.jpg"
    path.write_bytes(JPEG)
    assert local_cover(game(tmp_path), (tmp_path,)) == JPEG
    assert path.read_bytes() == JPEG


def test_nested_cover(tmp_path):
    folder = tmp_path / "appcache/librarycache/100/hash"
    folder.mkdir(parents=True)
    (folder / "library_600x900.jpg").write_bytes(JPEG)
    assert local_cover(game(tmp_path), (tmp_path,)) == JPEG


def test_link_and_oversized_cover_rejected(tmp_path, monkeypatch):
    cache = tmp_path / "appcache/librarycache"
    cache.mkdir(parents=True)
    outside = tmp_path / "outside.jpg"
    outside.write_bytes(JPEG)
    path = cache / "100_library_600x900.jpg"
    path.symlink_to(outside)
    assert local_cover(game(tmp_path), (tmp_path,)) is None
    path.unlink()
    path.write_bytes(JPEG)
    monkeypatch.setattr("gameunfold.library.steam_covers.MAX_IMAGE", 4)
    assert local_cover(game(tmp_path), (tmp_path,)) is None


def test_localized_and_high_resolution_cover(tmp_path):
    folder = tmp_path / "appcache/librarycache/100/hash"
    folder.mkdir(parents=True)
    path = folder / "library_600x900_2x_russian.png"
    raw = b"\x89PNG\r\n\x1a\nexample"
    path.write_bytes(raw)
    assert local_cover(game(tmp_path), (tmp_path,)) == raw


def test_legacy_capsule_alias(tmp_path):
    cache = tmp_path / "appcache/librarycache"
    cache.mkdir(parents=True)
    (cache / "100_library_capsule.jpg").write_bytes(JPEG)
    assert local_cover(game(tmp_path), (tmp_path,)) == JPEG
