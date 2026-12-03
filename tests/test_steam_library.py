"""Disposable Steam metadata fixtures; no installed client needed."""
import os

import pytest

from gameunfold.library.steam import parse_vdf, scan_steam


def library(root):
    (root / "steamapps/common").mkdir(parents=True)
    return root


def manifest(root, app_id, name="Demo", folder="Demo", flags="4", actual=None):
    path = root / "steamapps" / f"appmanifest_{app_id}.acf"
    path.write_text(
        f'"AppState" {{ "appid" "{actual or app_id}" "name" "{name}" '
        f'"installdir" "{folder}" "StateFlags" "{flags}" }}'
    )
    return path


def test_discover_multiple_libraries_and_alias(tmp_path):
    main = library(tmp_path / "steam")
    other = library(tmp_path / "external")
    alias = tmp_path / "alias"
    alias.symlink_to(main, target_is_directory=True)
    (main / "steamapps/common/Demo").mkdir()
    (other / "steamapps/common/Second").mkdir()
    (main / "steamapps/libraryfolders.vdf").write_text(
        f'"libraryfolders" {{ "0" {{ "path" "{main}" }} "1" "{other}" }}'
    )
    first = manifest(main, 100)
    second = manifest(other, 200, "Second", "Second")
    before = first.read_bytes(), second.read_bytes()
    result = scan_steam((main, alias))
    assert [g.app_id for g in result.games] == [100, 200]
    assert result.libraries == (main, other)
    assert not result.issues and not result.limited
    assert (first.read_bytes(), second.read_bytes()) == before


def test_invalid_manifests_and_incomplete_games(tmp_path):
    root = library(tmp_path / "steam")
    (root / "steamapps/common/Demo").mkdir()
    manifest(root, 100)
    manifest(root, 101, actual=999)
    manifest(root, 102, folder="..")
    manifest(root, 103, flags="2")
    manifest(root, 104, folder="Missing")
    result = scan_steam((root,))
    assert [g.app_id for g in result.games] == [100]
    assert len(result.issues) == 3


def test_no_follow_manifest_and_escaping_game_directory(tmp_path):
    root = library(tmp_path / "steam")
    outside = tmp_path / "outside"
    outside.mkdir()
    (root / "steamapps/common/Demo").symlink_to(outside, target_is_directory=True)
    source = manifest(root, 100)
    (root / "steamapps/appmanifest_101.acf").symlink_to(source)
    os.mkfifo(root / "steamapps/appmanifest_102.acf")
    result = scan_steam((root,))
    assert not result.games
    assert len(result.issues) == 3


@pytest.mark.parametrize("text", ['"a" {', '"a" "b" "A" "c"', '"a" }', 'unquoted'])
def test_parser_rejects_ambiguous_syntax(text):
    with pytest.raises(ValueError):
        parse_vdf(text)


def test_parser_comments_and_escaped_quotes():
    assert parse_vdf('// comment\n"Key" "a\\"b"') == {"key": 'a"b'}


def test_scan_cancellation(tmp_path):
    with pytest.raises(InterruptedError):
        scan_steam((tmp_path,), cancelled=lambda: True)


def test_manifest_size_limit(tmp_path, monkeypatch):
    root = library(tmp_path / "steam")
    (root / "steamapps/common/Demo").mkdir()
    manifest(root, 100)
    monkeypatch.setattr("gameunfold.library.steam.MAX_VDF_BYTES", 16)
    result = scan_steam((root,))
    assert not result.games and len(result.issues) == 1


def test_invalid_libraryfolders_object_preserves_main_library(tmp_path):
    root = library(tmp_path / "steam")
    (root / "steamapps/common/Demo").mkdir()
    manifest(root, 100)
    (root / "steamapps/libraryfolders.vdf").write_text('"libraryfolders" "invalid"')
    result = scan_steam((root,))
    assert [game.app_id for game in result.games] == [100]
    assert len(result.issues) == 1
    assert "Missing Steam libraryfolders object" in result.issues[0]


def test_duplicate_alias_and_missing_library_warning(tmp_path):
    main = library(tmp_path / "steam")
    alias = tmp_path / "alias"
    alias.symlink_to(main, target_is_directory=True)
    missing = tmp_path / "missing"
    (main / "steamapps/libraryfolders.vdf").write_text(
        f'"libraryfolders" {{ "0" "{main}" "1" "{missing}" }}'
    )
    result = scan_steam((main, alias))
    assert result.libraries == (main,)
    assert len(result.issues) == 1
    assert str(missing) in result.issues[0]


def test_service_classification_is_conservative(tmp_path):
    from gameunfold.library.steam import SteamGame, is_service

    for app_id, name, expected in (
        (1161040, "Renamed runtime", True),
        (100, "Proton Experimental", True),
        (101, "Project Zomboid Dedicated Server", True),
        (102, "Steam Linux Runtime 3.0 (sniper)", True),
        (103, "Proton Adventures", False),
        (104, "Cyberpunk 2077", False),
    ):
        assert is_service(SteamGame(app_id, name, tmp_path, tmp_path)) is expected
