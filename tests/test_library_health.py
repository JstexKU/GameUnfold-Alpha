import pytest

from gameunfold.library import health
from gameunfold.library.local import Library


def fixture(tmp_path):
    old, new = tmp_path / "old", tmp_path / "new"
    old.mkdir()
    new.mkdir()
    exe = old / "Game.exe"
    exe.write_bytes(b"MZ")
    library = Library(tmp_path / "library.sqlite3")
    library.save("Game", exe, arguments="--test", gamemode=True)
    original = library.list()[0]
    exe.unlink()
    (new / "Game.exe").write_bytes(b"MZnew")
    return library, old, new, original


def test_repair_preserves_identity(tmp_path):
    library, old, new, original = fixture(tmp_path)
    assert health.review(library)[0].status == "MISSING"
    rows = health.review(library, old, new)
    assert rows[0].status == "REPAIR"
    assert health.apply(library, old, new, rows) == (original.prefix_key,)
    repaired = library.list()[0]
    assert repaired.executable == str(new / "Game.exe")
    assert repaired.prefix_key == original.prefix_key
    assert repaired.arguments == original.arguments and repaired.gamemode
    assert health.review(library)[0].status == "READY"


def test_repair_rejects_changed_target(tmp_path):
    library, old, new, original = fixture(tmp_path)
    rows = health.review(library, old, new)
    (new / "Game.exe").write_bytes(b"MZchanged")
    with pytest.raises(ValueError):
        health.apply(library, old, new, rows)
    assert library.list()[0] == original


def test_existing_game_conflict(tmp_path):
    library, old, new, original = fixture(tmp_path)
    library.save("Existing", new / "Game.exe")
    rows = health.review(library, old, new)
    assert {row.status for row in rows} == {"CONFLICT"}
    with pytest.raises(ValueError):
        health.apply(library, old, new, rows)
    assert any(game == original for game in library.list())


def test_symlink_escape(tmp_path):
    library, old, new, _ = fixture(tmp_path)
    (new / "Game.exe").unlink()
    external = tmp_path / "external.exe"
    external.write_bytes(b"MZ")
    (new / "Game.exe").symlink_to(external)
    assert health.review(library, old, new)[0].status == "OUTSIDE_ROOT"


def test_individual_repair_with_changed_basename(tmp_path):
    library, _, new, original = fixture(tmp_path)
    target = new / "Renamed.exe"
    target.write_bytes(b"MZrenamed")
    individual = (original.prefix_key, str(target))
    rows = health.review(library, individual=individual)
    assert rows[0].status == "REPAIR"
    health.apply(library, None, None, rows, individual=individual)
    assert library.list()[0].executable == str(target)
    with pytest.raises(ValueError):
        health.review(library, individual=individual)


def test_resource_states_do_not_flag_new_prefix_or_unassigned_cover(tmp_path):
    library, _, new, original = fixture(tmp_path)
    runner = tmp_path / "proton"
    (runner / "files/bin").mkdir(parents=True)
    (runner / "proton").write_text("fixture")
    (runner / "proton").chmod(0o700)
    (runner / "files/bin/wine").touch()
    root = tmp_path / "prefixes"
    states = health.resources(library, str(runner), root)[original.prefix_key]
    assert (states.runner, states.prefix, states.cover) == ("READY", "NEW", "NONE")
    assert not states.problematic
    cover = new / "missing.png"
    cover.write_bytes(b"fixture")
    library.set_cover(original.prefix_key, cover)
    assert health.resources(library, str(runner), root)[original.prefix_key].cover == "READY"
    cover.unlink()
    states = health.resources(library, "", root)[original.prefix_key]
    assert states.runner == "UNSELECTED" and states.cover == "UNAVAILABLE"
    assert states.problematic


def test_prefix_pending_and_invalid_custom_root(tmp_path):
    library, _, _, original = fixture(tmp_path)
    root = tmp_path / "prefixes"
    directory = root / original.prefix_key
    directory.mkdir(parents=True)
    (directory / ".restore-pending").touch()
    states = health.resources(library, "", root)[original.prefix_key]
    assert states.prefix == "PENDING"
    custom = tmp_path / "missing"
    custom.mkdir()
    library.set_prefix_root(original.id, custom)
    assert health.resources(library, "", root)[original.prefix_key].prefix == "NEW"
    custom.rmdir()
    assert health.resources(library, "", root)[original.prefix_key].prefix == "UNAVAILABLE"


def test_hardlinked_repair_conflicts_with_existing_game(tmp_path):
    library, old, new, _ = fixture(tmp_path)
    alias = new / "Alias.exe"
    alias.hardlink_to(new / "Game.exe")
    library.save("Existing", alias)
    rows = health.review(library, old, new)
    assert {row.status for row in rows} == {"CONFLICT"}
    with pytest.raises(ValueError):
        health.apply(library, old, new, rows)


def test_batch_refuses_if_second_target_changes(tmp_path):
    library, old, new, original = fixture(tmp_path)
    second = old / "Second.exe"
    second.write_bytes(b"MZsecond")
    library.save("Second", second)
    before = library.list()
    second.unlink()
    replacement = new / second.name
    replacement.write_bytes(b"MZsecond")
    rows = health.review(library, old, new)
    assert all(row.status == "REPAIR" for row in rows)
    replacement.write_bytes(b"MZchanged")
    with pytest.raises(ValueError):
        health.apply(library, old, new, rows)
    assert library.list() == before
    assert library.list()[0] == original
