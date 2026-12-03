import json
import sqlite3
from contextlib import closing
from dataclasses import replace
from pathlib import Path

import pytest
from test_adaptive_series import sample

from gameunfold.hardware.probe import GPU, Hardware
from gameunfold.library.compatibility import Compatibility
from gameunfold.library.local import Library
from gameunfold.library.telemetry import Telemetry
from gameunfold.runners import adaptive_apply, adaptive_preview
from gameunfold.runners.adaptive_apply import commit, history, prepare
from gameunfold.runners.adaptive_series import summarize
from gameunfold.runners.overlay import Overlay
from gameunfold.runners.profiles import Profile


@pytest.fixture
def store(tmp_path, monkeypatch):
    exe = tmp_path / "game.exe"
    exe.write_bytes(b"MZ")
    library = Library(tmp_path / "library.db")
    for name in ("a", "b"):
        runner = tmp_path / name
        (runner / "files/bin").mkdir(parents=True)
        (runner / "proton").write_text(name)
        (runner / "proton").chmod(0o755)
        (runner / "files/bin/wine").write_text(name)
    library.save("Game", exe, mangohud=True)
    game, = library.list()
    compatibility = Compatibility(tmp_path / "compat.db")
    telemetry = Telemetry(tmp_path / "telemetry.db")
    overlay = Overlay(enabled=True, record=True)
    compatibility.set_overlay(game.prefix_key, overlay)
    gpu = GPU("0000:01:00.0", "NVIDIA", "1", "GPU", "discrete", "nvidia", None, True)
    hardware = Hardware("CPU", 1, 1, None, None, None, "kernel", None, None, (gpu,))
    monkeypatch.setattr(adaptive_preview, "discover_hardware", lambda: hardware)
    monkeypatch.setattr("gameunfold.runners.profiles.shutil.which", lambda name: name)
    monkeypatch.setattr("gameunfold.runners.fingerprint.driver_identity", lambda *_: "module")
    monkeypatch.setattr(adaptive_apply.platform, "release", lambda: "kernel")
    monkeypatch.setattr(adaptive_apply, "driver_identity", lambda _driver: "module")
    return library, compatibility, telemetry, game, overlay, tmp_path / "runners", sqlite3


def seed(store, setting):
    _, _, telemetry, game, overlay, root, _ = store
    default = str(root.parent / "a")
    hardware = adaptive_preview.discover_hardware()
    profile = Profile()
    baseline = adaptive_preview.configuration(
        game, default, profile, overlay, hardware, "auto", lambda: False,
    )
    new_game, new_runner, new_profile = game, default, profile
    if setting == "runner":
        new_runner = str(root.parent / "b")
    elif setting == "gamemode":
        new_game = replace(game, gamemode=True)
    else:
        new_profile = Profile("performance")
    target = adaptive_preview.configuration(
        new_game, new_runner, new_profile, overlay, hardware, "auto", lambda: False,
    )
    rows = [sample(n) for n in range(3)]
    for result in rows:
        result["a"]["configuration"] = baseline
        result["b"]["configuration"] = target
        result["changes"] = {
            k: [baseline[k], target[k]]
            for k in ("runner", "gamemode", "profile", "effective_mode") if baseline[k] != target[k]
        }
    with closing(telemetry.connect()) as conn, conn:
        for row in rows:
            conn.execute("INSERT INTO benchmarks(game_key,scene,result) VALUES(?,?,?)",
                         (game.prefix_key, row["scene"], json.dumps(row)))
    ref = rows[-1]
    series = summarize(ref, rows[::-1])
    assert series.reason == "repeatable"
    confirmed = adaptive_preview.preview(ref, series, game, default, profile, overlay, "auto")
    assert confirmed.reason == "ready"
    prepared = prepare(ref, series, confirmed, game, default, profile, overlay, "auto", lambda: False)
    return ref, series, prepared


def apply(store, setting, evidence=None):
    library, compatibility, telemetry, game, overlay, root, _ = store
    ref, series, prepared = evidence or seed(store, setting)
    return commit(library, compatibility, telemetry, game, Profile(), overlay,
                  ref, series, prepared, root)


@pytest.mark.parametrize("setting", ["runner", "gamemode", "profile"])
def test_atomic_change_and_journal(store, setting):
    library, compatibility, _, game, _, _, _ = store
    evidence = seed(store, setting)
    assert apply(store, setting, evidence) == 1
    row, = history(library, compatibility, game.prefix_key)
    assert row["setting"] == setting
    assert row["previous"] == (False if setting == "gamemode" else None)
    current, = library.list()
    if setting == "profile":
        assert compatibility.profile(game.prefix_key) == Profile("performance")
        assert current == game
    else:
        assert getattr(current, setting) == evidence[2].changes[0][2]
    assert not history(library, compatibility, "another-game")
    with pytest.raises(ValueError):
        apply(store, setting, evidence)
    assert len(history(library, compatibility, game.prefix_key)) == 1


def test_transaction_rolls_back_journal_on_update_failure(store):
    library, compatibility, _, game, _, _, sqlite3 = store
    evidence = seed(store, "gamemode")
    with closing(sqlite3.connect(library.path)) as conn, conn:
        conn.execute("CREATE TRIGGER reject_change BEFORE UPDATE ON games "
                     "BEGIN SELECT RAISE(ABORT, 'test failure'); END")
    with pytest.raises(sqlite3.IntegrityError):
        apply(store, "gamemode", evidence)
    assert not history(library, compatibility, game.prefix_key)
    assert library.list() == [game]


def test_stale_overlay_and_history_block(store):
    library, compatibility, telemetry, game, overlay, _, _ = store
    evidence = seed(store, "runner")
    compatibility.set_overlay(game.prefix_key, replace(overlay, font_size=30))
    with pytest.raises(ValueError, match="Recording settings changed"):
        apply(store, "runner", evidence)
    compatibility.set_overlay(game.prefix_key, overlay)
    with closing(telemetry.connect()) as conn, conn:
        conn.execute("DELETE FROM benchmarks")
    with pytest.raises(ValueError, match="Benchmark history changed"):
        apply(store, "runner", evidence)
    assert library.list() == [game]
    assert not history(library, compatibility, game.prefix_key)


def test_changed_file_before_commit(store):
    library, compatibility, _, game, _, _, _ = store
    evidence = seed(store, "runner")
    path = Path(game.executable)
    path.write_bytes(b"MZ changed")
    with pytest.raises(ValueError, match="Launch files"):
        apply(store, "runner", evidence)
    assert not history(library, compatibility, game.prefix_key)


def test_fresh_comparison_tuple_fields_normalized(store):
    ref, series, prepared = seed(store, "gamemode")
    ref["metrics"] = tuple(ref["metrics"])
    ref["issues"] = ()
    assert apply(store, "gamemode", (ref, series, prepared)) == 1


def test_profile_transaction_failure_preserves_absence(store):
    library, compatibility, _, game, _, _, _ = store
    evidence = seed(store, "profile")
    with closing(compatibility.connect()) as conn, conn:
        conn.execute("CREATE TRIGGER reject_profile BEFORE INSERT ON profiles "
                     "BEGIN SELECT RAISE(ABORT, 'test failure'); END")
    with pytest.raises(sqlite3.IntegrityError):
        apply(store, "profile", evidence)
    assert compatibility.profile(game.prefix_key) == Profile()
    assert not history(library, compatibility, game.prefix_key)


def test_incomplete_verification_and_wrong_context_block(store):
    library, compatibility, _, game, _, _, _ = store
    ref, series, prepared = seed(store, "runner")
    with pytest.raises(ValueError, match="Incomplete launch file"):
        apply(store, "runner", (ref, series, replace(prepared, identities=())))
    with pytest.raises(ValueError, match="Verification context"):
        apply(store, "runner", (ref, series, replace(prepared, kernel="other")))
    assert library.list() == [game]
    assert not history(library, compatibility, game.prefix_key)


def test_second_check_rejects_changed_candidate(store):
    library, compatibility, _, game, overlay, root, _ = store
    ref, series, _ = seed(store, "runner")
    default = str(root.parent / "a")
    confirmed = adaptive_preview.preview(ref, series, game, default, Profile(), overlay, "auto")
    (root.parent / "b" / "proton").write_text("replacement")
    with pytest.raises(ValueError, match="Recommendation changed"):
        prepare(ref, series, confirmed, game, default, Profile(), overlay, "auto", lambda: False)
    assert library.list() == [game]
    assert not history(library, compatibility, game.prefix_key)
