from dataclasses import replace

import pytest
from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QApplication, QInputDialog, QMessageBox

from gameunfold.graphics.simulation import NVIDIA
from gameunfold.library.compatibility import Compatibility
from gameunfold.library.local import Library
from gameunfold.runners.proton import Proton
from gameunfold.runners.recommend import recommend
from gameunfold.ui.app import Window


@pytest.fixture
def sample(tmp_path):
    exe = tmp_path / "Game.exe"
    exe.write_bytes(b"MZ")
    runners = []
    for name in ("GE-Proton10-1", "GE-Proton11-3", "Proton Experimental"):
        path = tmp_path / name
        (path / "files/bin").mkdir(parents=True)
        (path / "files/bin/wine").touch()
        (path / "proton").touch()
        (path / "proton").chmod(0o700)
        runners.append(Proton(name, path, "custom"))
    library = Library(tmp_path / "library.sqlite3")
    library.save("Game", exe, runners[0].path, gamemode=True, arguments='--foo "a b"')
    game, = library.list()
    return library, game, runners, Compatibility(tmp_path / "compat.sqlite3")


def observation(sample, index, verdict="works", outcome="exit_zero", **overrides):
    _, game, runners, store = sample
    data = {
        "key": game.prefix_key, "runner": runners[index].path, "executable": game.executable,
        "gpu": NVIDIA.pci, "arguments": ("--foo", "a b"), "gamemode": True,
        "mangohud": False, "outcome": outcome, "code": 0, "started": 100, "seconds": 60,
    }
    data.update(overrides)
    store.record(**data)
    row = store.observations(game.prefix_key)[0]
    store.mark(game.prefix_key, row["id"], verdict)


def ranking(sample, **kwargs):
    _, game, runners, store = sample
    return recommend(game, runners, store.observations(game.prefix_key), (NVIDIA,), **kwargs)


def test_confirmed_matches_beat_current(sample):
    observation(sample, 1)
    result = ranking(sample, summary={"tier": "borked"})
    assert result.choices[0].name == "GE-Proton11-3"
    assert result.choices[0].reason == "confirmed"
    assert result.community_tier == "borked"
    assert result.gpu == NVIDIA.pci


@pytest.mark.parametrize("overrides", [
    {"gpu": "0000:02:00.0"}, {"arguments": ("--different",)}, {"gamemode": False},
    {"mangohud": True}, {"executable": "/different.exe"},
])
def test_nonmatching_observations_not_promoted(sample, overrides):
    observation(sample, 1, **overrides)
    result = ranking(sample)
    assert result.choices[0].reason == "current"
    assert all(c.reason != "confirmed" for c in result.choices)


def test_exit_zero_and_cancellation_not_positive_evidence(sample):
    observation(sample, 1, verdict="unconfirmed")
    observation(sample, 2, verdict="unconfirmed", outcome="cancelled")
    assert [c.reason for c in ranking(sample).choices] == ["current", "untested", "untested"]


def test_recent_failure_supersedes_confirmed_result(sample):
    observation(sample, 1)
    observation(sample, 1, verdict="unconfirmed", outcome="failure", code=1)
    observation(sample, 0, verdict="fails")
    result = ranking(sample)
    assert result.choices[0].reason == "untested"
    assert result.choices[1].reason == "process_failure"
    assert result.choices[2].reason == "reported_failure"


def test_missing_runner_and_blocked_gpu(sample):
    _, game, runners, store = sample
    (runners[1].path / "proton").unlink()
    assert len(ranking(sample).choices) == 2
    result = recommend(game, runners, store.observations(game.prefix_key), ())
    assert result.blocked == "no_gpu" and not result.choices


def test_system_default_gpu_does_not_match_history(sample):
    observation(sample, 1)
    result = ranking(sample, preference="system")
    assert result.gpu is None
    assert result.choices[0].reason == "current"


def test_runner_selection_only_changes_runner(sample):
    library, game, runners, _ = sample
    library.select_runner(game, runners[1].path)
    current, = library.list()
    assert current == replace(game, runner=str(runners[1].path))
    with pytest.raises(ValueError, match="changed"):
        library.select_runner(game, runners[2].path)


def test_ui_confirmation_and_no_launch(sample, tmp_path, monkeypatch):
    library, game, runners, _ = sample
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "xdg"))
    app = QApplication.instance() or QApplication([])
    window = Window(QSettings(str(tmp_path / "settings.ini"), QSettings.Format.IniFormat),
                    library.path)
    page = window.library
    page.compatibility = sample[3]
    observation(sample, 1)
    monkeypatch.setattr("gameunfold.runners.profiles.shutil.which", lambda name: f"/bin/{name}")
    monkeypatch.setattr(page, "runner_options", lambda: runners)
    monkeypatch.setattr(page, "gpu_options", lambda: (NVIDIA,))
    monkeypatch.setattr(QInputDialog, "getItem", lambda *a: (a[3][0], True))
    monkeypatch.setattr(QMessageBox, "question", lambda *a: QMessageBox.StandardButton.No)
    calls = []
    page.play = lambda *args: calls.append(args)
    try:
        window.show_page("library")
        page.recommend_button.click()
        assert library.list()[0] == game
        monkeypatch.setattr(QMessageBox, "question", lambda *a: QMessageBox.StandardButton.Yes)
        page.recommend_button.click()
        assert library.list()[0].runner == str(runners[1].path)
        assert not calls
    finally:
        window.close()
        app.processEvents()


def test_different_profile_evidence_not_reused(sample):
    observation(sample, 1, profile="mangohud-fps:30:hud:0")
    assert ranking(sample).choices[0].reason == "current"
    result = ranking(sample, profile="mangohud-fps:30:hud:0")
    assert result.choices[0].reason == "confirmed"


def test_new_game_recommendation_is_conservative(sample):
    from gameunfold.runners.recommend import recommend_new

    _, _, runners, _ = sample
    result = recommend_new(runners, (NVIDIA,), default=str(runners[1].path))
    assert result.choices[0].path == runners[1].path
    assert all(choice.observation is None for choice in result.choices)
    assert recommend_new(runners, ()).blocked == "no_gpu"
    assert not recommend_new([], (NVIDIA,)).choices
    explicit = recommend_new([], (NVIDIA,), default=str(runners[2].path))
    assert explicit.choices[0].path == runners[2].path
