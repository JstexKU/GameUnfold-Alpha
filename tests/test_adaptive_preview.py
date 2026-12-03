from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import pytest

from gameunfold.hardware.probe import GPU
from gameunfold.library.local import Game
from gameunfold.runners import adaptive_preview
from gameunfold.runners.adaptive_preview import configuration, preview
from gameunfold.runners.adaptive_series import Series
from gameunfold.runners.overlay import Overlay
from gameunfold.runners.profiles import Profile


@pytest.fixture
def setup(tmp_path, monkeypatch):
    exe = tmp_path / "game.exe"
    exe.write_bytes(b"MZ")
    runners = []
    for name in ("a", "b"):
        runner = tmp_path / name
        (runner / "files/bin").mkdir(parents=True)
        (runner / "proton").write_text(name)
        (runner / "proton").chmod(0o755)
        (runner / "files/bin/wine").write_text(name)
        runners.append(str(runner))
    gpu = GPU("0000:01:00.0", "NVIDIA", "1", "GPU", "discrete", "nvidia", None, True)
    hardware = SimpleNamespace(gpus=(gpu,), cpu="CPU", kernel="kernel")
    monkeypatch.setattr(adaptive_preview, "discover_hardware", lambda: hardware)
    monkeypatch.setattr("gameunfold.runners.profiles.shutil.which", lambda name: name)
    monkeypatch.setattr("gameunfold.runners.fingerprint.driver_identity", lambda driver, root: "v1")
    game = Game(1, "Game", str(exe), runners[0], False, True, "key", None)
    profile, overlay = Profile(), Overlay(enabled=True, record=True)
    configs = [configuration(game, runner, profile, overlay, hardware, "auto", lambda: False)
               for runner in runners]
    reference = {side: {"configuration": c} for side, c in zip(("a", "b"), configs, strict=True)}
    series = Series("repeatable", 3, candidate="B", setting="runner")
    return reference, series, game, profile, overlay, hardware, runners


def run(setup, **kwargs):
    ref, series, game, profile, overlay, _, runners = setup
    return preview(kwargs.get("reference", ref), kwargs.get("series", series),
                   kwargs.get("game", game), runners[0], kwargs.get("profile", profile),
                   kwargs.get("overlay", overlay), "auto", kwargs.get("cancelled", lambda: False))


def test_ready_read_only_and_already_current(setup):
    _, _, game, _, _, _, runners = setup
    result = run(setup)
    assert result.reason == "ready"
    assert result.changes == (("runner", runners[0], runners[1]),)
    assert game.runner == runners[0]
    assert run(setup, game=replace(game, runner=runners[1])).reason == "already_current"


@pytest.mark.parametrize("field,value", [("arguments", "--changed"), ("gpu", "system"),
                                         ("mangohud", False)])
def test_current_settings_changed(setup, field, value):
    game = replace(setup[2], **{field: value})
    assert run(setup, game=game).reason in ("stale_baseline", "unavailable")


def test_changed_executable_and_candidate(setup):
    ref, _, game, _, _, _, runners = setup
    candidate = Path(runners[1]) / "proton"
    candidate.write_text("changed")
    assert run(setup).reason == "stale_candidate"
    Path(game.executable).write_bytes(b"MZ changed")
    assert run(setup).reason == "stale_baseline"
    assert ref["b"]["configuration"]["runner"] == runners[1]


def test_no_consensus_cancel_and_changed_kernel(setup):
    assert run(setup, series=Series("mixed")).reason == "no_consensus"
    assert run(setup, cancelled=lambda: True).reason == "cancelled"
    setup[5].kernel = "updated"
    assert run(setup).reason == "stale_baseline"


def test_gamemode_preview(setup):
    ref, _, game, profile, overlay, hardware, runners = setup
    ref["b"]["configuration"] = configuration(
        replace(game, gamemode=True), runners[0], profile, overlay, hardware, "auto", lambda: False,
    )
    result = run(setup, series=Series("repeatable", 3, candidate="B", setting="gamemode"))
    assert result.changes == (("gamemode", False, True),)
    assert not game.gamemode


def test_profile_preview(setup):
    ref, _, game, _, overlay, hardware, runners = setup
    ref["b"]["configuration"] = configuration(
        game, runners[0], Profile("performance"), overlay, hardware, "auto", lambda: False,
    )
    result = run(setup, series=Series("repeatable", 3, candidate="B", setting="profile"))
    assert result.changes == (("profile", "custom", "performance"),)
