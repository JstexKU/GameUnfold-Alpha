from copy import deepcopy

import pytest

from gameunfold.runners.adaptive_series import summarize


def sample(n, fps=(60, 75), frame=(16, 12), reverse=False):
    config = {
        "runner": "/proton/a", "executable": "/game.exe", "gpu": "0000:01:00.0",
        "gpu_name": "GPU", "cpu": "CPU", "kernel": "6.12", "gpu_driver": "nvidia",
        "arguments": [], "profile": "custom", "effective_mode": "custom",
        "fps_limit": None, "gamemode": False, "mangohud": True, "signature": "recording",
        "executable_sha256": "a" * 64, "gpu_module_identity": "version=1",
        "proton_sha256": "b" * 64, "wine_sha256": "c" * 64, "launch_files_stable": True,
    }
    result = {
        "scene": "route", "adaptive_evidence_version": 1, "comparable": True, "issues": [],
        "changes": {"runner": ["/proton/a", "/proton/b"]},
        "a": {"configuration": config, "launch": f"{n}-a", "outcome": "exit_zero",
              "duration_s": 60, "samples": 601},
        "b": {"configuration": {**config, "runner": "/proton/b"}, "launch": f"{n}-b",
              "outcome": "exit_zero", "duration_s": 60, "samples": 601},
        "metrics": [
            {"label": "FPS mean", "a": fps[0], "b": fps[1], "delta": fps[1] - fps[0]},
            {"label": "Frame time P99 (ms)", "a": frame[0], "b": frame[1],
             "delta": frame[1] - frame[0]},
        ],
    }
    if reverse:
        result["a"], result["b"] = result["b"], result["a"]
        result["changes"]["runner"].reverse()
        for metric in result["metrics"]:
            metric["a"], metric["b"] = metric["b"], metric["a"]
            metric["delta"] *= -1
    return result


def test_three_pairs_and_reversed_orientation():
    ref = sample(0)
    history = [sample(2, reverse=True), sample(1), ref]
    before = deepcopy(history)
    result = summarize(ref, history)
    assert (result.reason, result.candidate, result.setting) == ("repeatable", "B", "runner")
    assert result.independent == 3
    assert result.fps_gain == pytest.approx(25)
    assert result.p99_gain == pytest.approx(25)
    assert summarize(sample(0, reverse=True), history).candidate == "A"
    assert history == before


def test_duplicate_and_shared_launch_do_not_count():
    ref = sample(0)
    shared = sample(1)
    shared["a"]["launch"] = ref["a"]["launch"]
    result = summarize(ref, [ref, sample(0, reverse=True), shared, sample(2)])
    assert (result.reason, result.independent, result.reused) == ("insufficient", 2, 2)


@pytest.mark.parametrize("fps,frame", [((80, 60), (12, 16)), ((60, 61), (16, 16))])
def test_conflicting_or_inconclusive_overlapping_pair_blocks(fps, frame):
    ref = sample(0)
    conflict = sample(0, fps, frame)
    result = summarize(ref, [ref, sample(1), sample(2), conflict])
    assert result.reason == "mixed" and result.candidate is None


@pytest.mark.parametrize("field,value", [
    ("kernel", "changed"), ("gpu_driver", "changed"), ("arguments", ["other"]),
    ("executable_sha256", "d" * 64), ("gpu_module_identity", "changed"),
    ("proton_sha256", "d" * 64), ("signature", "other"), ("fps_limit", 60),
])
def test_changed_context_or_configuration_is_excluded(field, value):
    ref, other = sample(0), sample(2)
    for side in ("a", "b"):
        other[side]["configuration"][field] = value
    result = summarize(ref, [ref, sample(1), other])
    assert result.reason == "insufficient" and result.excluded == 1


@pytest.mark.parametrize("change", ["scene", "legacy", "quality", "missing", "bad_metric",
                                    "same_launch", "wrong_changes", "outcome"])
def test_ineligible_snapshots_not_counted(change):
    ref, other = sample(0), sample(2)
    if change == "scene":
        other["scene"] = "different"
    elif change == "legacy":
        del other["adaptive_evidence_version"]
    elif change == "quality":
        other["issues"] = ["incomplete"]
    elif change == "missing":
        del other["a"]["configuration"]["wine_sha256"]
    elif change == "bad_metric":
        other["metrics"][0]["b"] = float("nan")
    elif change == "same_launch":
        other["a"]["launch"] = other["b"]["launch"]
    elif change == "wrong_changes":
        other["changes"] = {"gamemode": [False, True]}
    else:
        other["b"]["outcome"] = "cancelled"
    result = summarize(ref, [ref, sample(1), other])
    assert result.reason == "insufficient" and result.excluded == 1


def test_legacy_reference_and_history_limit():
    ref = sample(0)
    assert summarize({}, [ref]).reason == "unavailable"
    result = summarize(ref, [ref] * 30 + [sample(1), sample(2)])
    assert result.independent == 1 and result.reused == 29
