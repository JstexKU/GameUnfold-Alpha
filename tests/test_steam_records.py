"""Steam references do not adopt Steam prefixes or mutate installed content."""
import pytest

from gameunfold.library.steam import scan_steam
from gameunfold.library.steam_records import SteamRecords


def fixture(root, app_id=100):
    apps = root / "steamapps"
    (apps / "common/Demo").mkdir(parents=True)
    manifest = apps / f"appmanifest_{app_id}.acf"
    manifest.write_text(
        f'"AppState" {{ "appid" "{app_id}" "name" "Demo" "installdir" "Demo" "StateFlags" "4" }}'
    )
    return scan_steam((root,)).games[0], manifest


def test_persistent_reference_and_duplicate(tmp_path):
    game, manifest = fixture(tmp_path / "steam")
    path = tmp_path / "references.sqlite3"
    store = SteamRecords(path)
    before = manifest.read_bytes()
    assert store.list() == () and not path.exists()
    assert store.add(game)
    assert not SteamRecords(path).add(game)
    assert SteamRecords(path).list() == (game,)
    assert manifest.read_bytes() == before
    assert not (game.library / "steamapps/compatdata").exists()
    assert store.remove(game)
    assert not store.remove(game)
    assert game.directory.is_dir() and manifest.read_bytes() == before


def test_duplicate_appid_different_installation_rejected(tmp_path):
    first, _ = fixture(tmp_path / "first")
    second, _ = fixture(tmp_path / "second")
    store = SteamRecords(tmp_path / "references.sqlite3")
    assert store.add(first)
    with pytest.raises(ValueError, match="already registered"):
        store.add(second)
    assert store.list() == (first,)
    assert not store.remove(second)


def test_changed_installation_rejected_before_database_creation(tmp_path):
    game, manifest = fixture(tmp_path / "steam")
    manifest.write_text(manifest.read_text().replace('"Demo" "installdir"', '"Other" "installdir"'))
    path = tmp_path / "references.sqlite3"
    with pytest.raises(ValueError, match="changed"):
        SteamRecords(path).add(game)
    assert not path.exists()
