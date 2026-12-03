"""Steam handoff tests with disposable manifests and fake client identities."""
import pytest

from gameunfold.library.steam import scan_steam
from gameunfold.library.steam_records import SteamRecords
from gameunfold.runners import steam


@pytest.fixture
def installed(tmp_path, monkeypatch):
    root = tmp_path / "steam"
    apps = root / "steamapps"
    (apps / "common/Demo").mkdir(parents=True)
    manifest = apps / "appmanifest_100.acf"
    manifest.write_text(
        '"AppState" { "appid" "100" "name" "Demo" "installdir" "Demo" "StateFlags" "4" }'
    )
    game = scan_steam((root,)).games[0]
    records = SteamRecords(tmp_path / "records.sqlite3")
    records.add(game)
    executable = tmp_path / "fake-steam"
    executable.write_text("#!/bin/sh\nexit 0\n")
    executable.chmod(0o700)
    monkeypatch.setattr(steam, "STEAM", executable)
    return records, game, manifest, steam.client_at("native", executable)


def test_dispatch_exact_native_argv(installed, monkeypatch):
    records, game, _, client = installed
    calls = []
    monkeypatch.setenv("SECRET_TOKEN", "secret")
    steam.dispatch(records, game, client, lambda argv, env: calls.append((argv, env)) or True)
    assert calls[0][0] == (str(client.executable), "-applaunch", "100")
    assert "SECRET_TOKEN" not in calls[0][1]


def test_dispatch_rejects_changed_manifest(installed):
    records, game, manifest, client = installed
    manifest.unlink()
    with pytest.raises(OSError):
        steam.dispatch(records, game, client, lambda *_: pytest.fail("Unexpected dispatch"))


def test_dispatch_rejects_changed_client(installed):
    records, game, _, client = installed
    client.executable.write_text("changed")
    with pytest.raises(ValueError, match="client changed"):
        steam.dispatch(records, game, client, lambda *_: pytest.fail("Unexpected dispatch"))


def test_flatpak_argv_and_invalid_id():
    client = steam.Client("flatpak", steam.FLATPAK, ())
    assert steam.command(client, 100) == (
        str(steam.FLATPAK), "run", "com.valvesoftware.Steam", "-applaunch", "100",
    )
    for invalid in (True, 0, -1, 2**32, "100;foo"):
        with pytest.raises(ValueError):
            steam.command(client, invalid)


def test_dispatch_failure(installed):
    records, game, _, client = installed
    with pytest.raises(RuntimeError, match="Could not start"):
        steam.dispatch(records, game, client, lambda *_: False)
