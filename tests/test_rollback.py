from contextlib import closing
from dataclasses import replace

import pytest
from test_adaptive_apply import apply, seed
from test_adaptive_apply import store as _shared_store

from gameunfold.runners.adaptive_apply import history
from gameunfold.runners.profiles import Profile
from gameunfold.runners.rollback import preview, restore

store = _shared_store


def plan(store, setting):
    library, compatibility, _, game, _, root, _ = store
    apply(store, setting)
    source = "profile" if setting == "profile" else "library"
    return preview(library, compatibility, source, 1, game.prefix_key, str(root.parent / "a"))


def undo(store, confirmed, default=None):
    library, compatibility, _, _, _, root, _ = store
    return restore(library, compatibility, confirmed, default or str(root.parent / "a"), root)


@pytest.mark.parametrize("setting", ["runner", "gamemode", "profile"])
def test_restore_raw_previous_value(store, setting):
    library, compatibility, _, game, _, _, _ = store
    confirmed = plan(store, setting)
    assert undo(store, confirmed) == confirmed
    assert library.list() == [game]
    assert compatibility.profile(game.prefix_key) == Profile()
    row, = history(library, compatibility, game.prefix_key)
    assert row['rollback_status'] == 'restored' and row['rolled_back'] is not None
    with pytest.raises(ValueError, match="already rolled back"):
        undo(store, confirmed)


def test_manual_edit_away_and_back_blocks_rollback(store):
    library, _, _, game, _, _, sqlite3 = store
    confirmed = plan(store, "gamemode")
    with closing(sqlite3.connect(library.path)) as conn, conn:
        conn.execute("UPDATE games SET gamemode=0 WHERE id=?", (game.id,))
        conn.execute("UPDATE games SET gamemode=1 WHERE id=?", (game.id,))
    with pytest.raises(ValueError, match="Setting changed"):
        undo(store, confirmed)


def test_profile_edit_away_and_back_blocks_rollback(store):
    _, compatibility, _, game, _, _, _ = store
    confirmed = plan(store, "profile")
    compatibility.set_profile(game.prefix_key, Profile())
    compatibility.set_profile(game.prefix_key, Profile("performance"))
    with pytest.raises(ValueError, match="Setting changed"):
        undo(store, confirmed)


def test_inherited_default_and_missing_runner(store):
    _, _, _, _, _, root, _ = store
    confirmed = plan(store, "runner")
    assert confirmed.restore is None
    assert confirmed.inherited_runner == str(root.parent / "a")
    with pytest.raises(ValueError, match="preview changed"):
        undo(store, confirmed, str(root.parent / "b"))
    (root.parent / "a" / "proton").unlink()
    with pytest.raises(ValueError, match="Previous Proton"):
        undo(store, confirmed)


def test_legacy_row_not_eligible(store):
    library, compatibility, _, game, _, root, sqlite3 = store
    apply(store, "gamemode", seed(store, "gamemode"))
    with closing(sqlite3.connect(library.path)) as conn, conn:
        conn.execute("DELETE FROM adaptive_undo_tokens")
    with pytest.raises(ValueError, match="Legacy"):
        preview(library, compatibility, "library", 1, game.prefix_key, str(root.parent / "a"))


def test_rollback_failure_is_atomic(store):
    library, _, _, _, _, _, sqlite3 = store
    confirmed = plan(store, "gamemode")
    with closing(sqlite3.connect(library.path)) as conn, conn:
        conn.execute("CREATE TRIGGER fail_restore BEFORE UPDATE ON adaptive_undo_tokens "
                     "BEGIN SELECT RAISE(ABORT, 'test failure'); END")
    with pytest.raises(sqlite3.IntegrityError):
        undo(store, confirmed)
    assert library.list()[0].gamemode
    with closing(sqlite3.connect(library.path)) as conn, conn:
        conn.execute("DROP TRIGGER fail_restore")
    assert undo(store, confirmed) == confirmed


def test_mismatched_preview_rejected(store):
    library, _, _, _, _, _, _ = store
    confirmed = plan(store, "gamemode")
    with pytest.raises(ValueError, match="preview changed"):
        undo(store, replace(confirmed, restore=True))
    assert library.list()[0].gamemode


def test_history_reports_superseded_and_legacy(store):
    library, compatibility, _, game, _, _, sqlite3 = store
    plan(store, "gamemode")
    assert history(library, compatibility, game.prefix_key)[0]["rollback_status"] == "review"
    with closing(sqlite3.connect(library.path)) as conn, conn:
        conn.execute("UPDATE games SET gamemode=0 WHERE id=?", (game.id,))
    assert history(library, compatibility, game.prefix_key)[0]["rollback_status"] == "superseded"
    with closing(sqlite3.connect(library.path)) as conn, conn:
        conn.execute("DELETE FROM adaptive_undo_tokens")
    assert history(library, compatibility, game.prefix_key)[0]["rollback_status"] == "legacy"


def test_runner_replaced_at_same_path_after_preview(store):
    _, _, _, _, _, root, _ = store
    confirmed = plan(store, "runner")
    (root.parent / "a" / "proton").write_text("replacement")
    with pytest.raises(ValueError, match="preview changed"):
        undo(store, confirmed)


def test_missing_tracking_trigger_blocks_restore(store):
    library, _, _, _, _, _, sqlite3 = store
    confirmed = plan(store, "gamemode")
    with closing(sqlite3.connect(library.path)) as conn, conn:
        conn.execute("DROP TRIGGER adaptive_rev_gamemode_update")
    with pytest.raises(ValueError, match="tracking incomplete"):
        undo(store, confirmed)
    assert library.list()[0].gamemode


def test_restore_preserves_game_prefix_and_other_settings(store):
    library, compatibility, _, game, _, root, sqlite3 = store
    confirmed = plan(store, "gamemode")
    prefix = root.parent / "prefix"
    prefix.mkdir()
    save = prefix / "save.dat"
    save.write_bytes(b"save data")
    exe = root.parent / "game.exe"
    before = exe.read_bytes()
    with closing(sqlite3.connect(library.path)) as conn, conn:
        conn.execute("UPDATE games SET favorite=1,prefix_root=? WHERE id=?",
                     (str(prefix), game.id))
    compatibility.set_profile(game.prefix_key, Profile("performance"))
    undo(store, confirmed)
    current, = library.list()
    assert not current.gamemode and current.favorite
    assert current.prefix_root == str(prefix)
    assert compatibility.profile(game.prefix_key) == Profile("performance")
    assert save.read_bytes() == b"save data"
    assert exe.read_bytes() == before


def test_other_game_cannot_use_journal(store):
    library, compatibility, _, _, _, root, _ = store
    confirmed = plan(store, "gamemode")
    with pytest.raises(ValueError, match="entry not found"):
        preview(library, compatibility, confirmed.source, confirmed.journal,
                "different-game", str(root.parent / "a"))
