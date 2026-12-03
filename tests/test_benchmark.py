from copy import deepcopy

import pytest
from PySide6.QtWidgets import QApplication, QTableWidget

from gameunfold.library.telemetry import Telemetry
from gameunfold.runners.adaptive import advise
from gameunfold.runners.benchmark import compare
from gameunfold.ui.benchmark import BenchmarkDialog


@pytest.fixture
def pair(tmp_path):
    store = Telemetry(tmp_path / "telemetry.db")
    config = {
        "runner": "/proton/a", "executable": "/game.exe", "gpu": "0000:01:00.0",
        "gpu_name": "GPU", "cpu": "CPU", "kernel": "6.12", "gpu_driver": "nvidia",
        "arguments": [], "profile": "custom", "effective_mode": "custom",
        "fps_limit": None, "gamemode": False, "mangohud": True, "signature": "recording",
        "executable_sha256": "a" * 64, "gpu_module_identity": "version=1",
        "proton_sha256": "b" * 64, "wine_sha256": "c" * 64, "launch_files_stable": True,
    }
    paths = []
    for index, fps in enumerate((60, 75)):
        log = tmp_path / f"{index}.log"
        folder = log.with_suffix(".mangohud")
        folder.mkdir()
        rows = ["fps,frametime,gpu_power,gpu_load,elapsed"]
        rows += [f"{fps},{1000/fps},0,80,{i*100000000}" for i in range(601)]
        (folder / "game.csv").write_text("\n".join(rows) + "\n")
        store.record("game", log, index, {**config, "runner": f"/proton/{index}"},
                     "exit_zero")
        paths.append(str(log))
    return store, *paths


def sessions(pair):
    store, a, b = pair
    return store.session("game", a), store.session("game", b)


def test_comparison_deltas_and_unknown_sensor(pair):
    a, b = sessions(pair)
    result = compare(a, 0, b, 0, "same scene", True)
    assert result.comparable and set(result.changes) == {"runner"}
    assert result.metrics[0]["delta"] == 15
    assert result.metrics[0]["percent"] == 25
    power = next(row for row in result.metrics if row["label"] == "GPU power (W)")
    assert power["delta"] is None


@pytest.mark.parametrize(("field", "value", "issue"), [
    ("gpu", "different", "different_context:gpu"),
    ("gpu_driver", None, "unknown_context:gpu_driver"),
    ("arguments", ["--different"], "different_context:arguments"),
    ("kernel", "other", "different_context:kernel"),
])
def test_context_guard(pair, field, value, issue):
    a, b = sessions(pair)
    b["configuration"][field] = value
    assert issue in compare(a, 0, b, 0, "scene", True).issues


def test_unconfirmed_scene_and_cap(pair):
    a, b = sessions(pair)
    b["configuration"]["fps_limit"] = 60
    result = compare(a, 0, b, 0, "scene", False)
    assert not result.comparable and "scene_not_confirmed" in result.issues
    assert "different_caps_not_uncapped_throughput" in result.notes


@pytest.mark.parametrize(("field", "value", "issue"), [
    ("duration_s", 10, "B:short_or_untimed_recording"),
    ("limited", True, "B:incomplete_data"),
    ("rejected", 1, "B:incomplete_data"),
    ("samples", 10, "B:short_or_untimed_recording"),
])
def test_record_quality(pair, field, value, issue):
    a, b = sessions(pair)
    b["measurements"]["records"][0][field] = value
    assert issue in compare(a, 0, b, 0, "scene", True).issues


def test_exit_failure_and_different_intervals(pair):
    a, b = sessions(pair)
    b["outcome"] = "cancelled"
    b["measurements"]["records"][0]["duration_s"] = 100
    result = compare(a, 0, b, 0, "scene", True)
    assert {"B:process_not_exit_zero", "different_sample_interval",
            "different_recording_duration"} <= set(result.issues)


def test_missing_fps_coverage(pair):
    a, b = sessions(pair)
    b["measurements"]["records"][0]["stats"]["fps"]["count"] = 1
    result = compare(a, 0, b, 0, "scene", True)
    assert "B:missing_fps" in result.issues and result.metrics[0]["delta"] is None


def test_same_launch_and_cross_game_rejected(pair):
    a, b = sessions(pair)
    with pytest.raises(ValueError):
        compare(a, 0, a, 0, "scene", True)
    b = deepcopy(b)
    b["game_key"] = "other"
    with pytest.raises(ValueError):
        compare(a, 0, b, 0, "scene", True)


def test_snapshot_and_history(pair):
    store, a, b = pair
    result = store.save_comparison("game", a, 0, b, 0, "scene", True)
    assert result["comparable"]
    restored = Telemetry(store.path)
    row, = restored.comparisons("game")
    assert restored.comparison("game", row["id"])["metrics"][0]["delta"] == 15
    assert not restored.comparisons("other")
    with pytest.raises(ValueError):
        restored.comparison("other", row["id"])


def test_dialog_renders_comparison(pair, monkeypatch):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    app = QApplication.instance() or QApplication([])
    store, a, b = pair
    result = store.save_comparison("game", a, 0, b, 0, "scene", True)
    dialog = BenchmarkDialog(None, result, True)
    dialog.show()
    app.processEvents()
    table = dialog.findChild(QTableWidget)
    assert table.item(0, 3).text() == "15.00"
    assert table.item(0, 4).text() == "25.00%"
    assert not dialog.grab().isNull()
    dialog.close()
    app.processEvents()

def test_irregular_and_legacy_sample_spacing(pair):
    a, b = sessions(pair)
    record = b["measurements"]["records"][0]
    record["interval_max_s"] = 10
    result = compare(a, 0, b, 0, "scene", True)
    assert not result.comparable
    assert "B:irregular_sample_spacing" in result.issues
    del record["interval_median_s"]
    assert "B:unknown_sample_spacing" in compare(a, 0, b, 0, "scene", True).issues

def test_fingerprint_context_guards(pair):
    a, b = sessions(pair)
    b["configuration"]["executable_sha256"] = "d" * 64
    b["configuration"]["gpu_module_identity"] = "version=2"
    result = compare(a, 0, b, 0, "scene", True)
    assert {"different_context:executable_sha256",
            "different_context:gpu_module_identity"} <= set(result.issues)


def test_legacy_fingerprint_and_runner_replacement(pair):
    a, b = sessions(pair)
    config = b["configuration"]
    config["runner"] = a["configuration"]["runner"]
    config["wine_sha256"] = "d" * 64
    assert "runner_content_changed_at_same_path" in compare(a, 0, b, 0, "scene", True).issues
    del config["proton_sha256"]
    del config["launch_files_stable"]
    assert {"unknown_context:proton_sha256", "launch_file_stability_unconfirmed"} <= set(
        compare(a, 0, b, 0, "scene", True).issues
    )

def test_saved_and_fresh_adaptive_evidence(pair):
    store, a, b = pair
    result = store.save_comparison("game", a, 0, b, 0, "scene", True)
    assert advise(result).candidate == "B"
    row, = store.comparisons("game")
    assert advise(store.comparison("game", row["id"])).candidate == "B"
    del result["adaptive_evidence_version"]
    assert advise(result).reason == "legacy"


def test_adaptive_history_is_game_scoped(pair):
    store, a, b = pair
    result = store.save_comparison("game", a, 0, b, 0, "scene", True)
    store.save_comparison("game", b, 0, a, 0, "scene", True)
    history = store.adaptive_history("game", result)
    assert history.independent == 1 and history.reused == 1
    assert history.reason == "insufficient"
    assert store.adaptive_history("other", result).independent == 0
