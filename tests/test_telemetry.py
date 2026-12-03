import csv

import pytest
from PySide6.QtWidgets import QApplication

from gameunfold.library.telemetry import Telemetry
from gameunfold.runners import telemetry
from gameunfold.runners.telemetry import collect, parse_csv
from gameunfold.ui.telemetry import TelemetryDialog

CSV = (
    b"os,cpu,gpu,ram,kernel,driver,cpuscheduler\n"
    b"Linux,Fixture CPU,Fixture GPU,16,6.12,driver,default\n"
    b"fps,frametime,cpu_load,gpu_load,gpu_temp,gpu_vram_used,ram_used,elapsed\n"
    b"20,50,40,80,65,3,6,100000000\n"
    b"60,16.7,50,90,70,4,7,200000000\n"
    b"100,10,60,100,75,5,8,300000000\n"
)


def test_native_header_and_statistics():
    record = parse_csv(CSV)
    assert record["samples"] == 3 and record["rejected"] == 0
    assert record["axis"] == "seconds"
    assert record["duration_s"] == pytest.approx(.2)
    assert record["stats"]["fps"]["mean"] == 60
    assert record["stats"]["fps"]["p01"] == pytest.approx(20.8)
    assert record["stats"]["frametime"]["p99"] == pytest.approx(49.334)
    assert record["stats"]["gpu_load"]["max"] == 100
    assert record["below_30_pct"] == pytest.approx(100 / 3)
    assert record["plot"][0]["x"] == .1


def test_versioned_header():
    data = b"v1\n0.8.2\n------SYSTEM INFO------\n" + CSV.replace(
        b"fps,frametime", b"------FRAME METRICS------\nfps,frametime",
    )
    assert parse_csv(data)["samples"] == 3


def test_invalid_cells_are_not_zero():
    record = parse_csv(
        b"fps,frametime,gpu_load,elapsed\n"
        b"NaN,10,101,100000000\n"
        b"60,inf,90,200000000\n"
        b"bad,row\n"
    )
    assert record["samples"] == 2 and record["rejected"] == 1
    assert record["stats"]["fps"]["count"] == 1
    assert record["stats"]["gpu_load"]["mean"] == 90
    assert record["plot"][0]["fps"] is None


@pytest.mark.parametrize("data", [
    b"fps,frametime,fps\n1,2,3\n",
    b"not,a,log\n",
    b"fps,frametime\nNaN,inf\n",
])
def test_invalid_logs(data):
    with pytest.raises(ValueError):
        parse_csv(data)


def test_bad_csv():
    with pytest.raises(csv.Error):
        parse_csv(b'fps,frametime\n"unterminated\n')


def test_sample_axis_on_nonmonotonic_elapsed():
    data = b"fps,frametime,elapsed\n60,16,200\n40,25,100\n"
    record = parse_csv(data)
    assert record["axis"] == "sample" and record["duration_s"] is None


def test_row_limit_and_plot_reduction(monkeypatch):
    monkeypatch.setattr(telemetry, "MAX_ROWS", 5)
    monkeypatch.setattr(telemetry, "PLOT_POINTS", 2)
    record = parse_csv(b"fps,frametime\n" + b"60,16\n" * 10)
    assert record["limited"] and record["samples"] == 5
    assert record["plot"][-1]["x"] == 4
    assert len(record["plot"]) <= 3


def test_file_limit_and_symlinks(tmp_path, monkeypatch):
    (tmp_path / "a.csv").write_bytes(CSV)
    (tmp_path / "b.csv").symlink_to(tmp_path / "a.csv")
    (tmp_path / "c.csv").write_bytes(CSV)
    (tmp_path / "a_summary.csv").write_text("not a sample file")
    monkeypatch.setattr(telemetry, "MAX_FILES", 2)
    result = collect(tmp_path)
    assert result["limited"] and len(result["records"]) == 1
    assert result["errors"][0]["file"] == "b.csv"


def test_oversized_and_incomplete_files(tmp_path, monkeypatch):
    monkeypatch.setattr(telemetry, "MAX_BYTES", 100)
    (tmp_path / "big.csv").write_bytes(CSV)
    (tmp_path / "partial.csv").write_bytes(b"fps,frametime\n60,16")
    result = collect(tmp_path)
    assert not result["records"] and len(result["errors"]) == 2


def test_history_retains_identity_and_separate_files(tmp_path):
    store = Telemetry(tmp_path / "measurements.sqlite3")
    log = tmp_path / "launch.log"
    folder = log.with_suffix(".mangohud")
    folder.mkdir()
    (folder / "one.csv").write_bytes(CSV)
    (folder / "two.csv").write_bytes(b"fps,frametime\n30,33\n")
    config = {"runner": "/proton", "gpu": "pci", "profile": "balanced"}
    store.record("a", log, 100, config, "exit_zero")
    store.record("a", log, 101, {}, "failure")
    restored = Telemetry(store.path)
    assert len(restored.history("a")) == 1 and not restored.history("b")
    session = restored.session("a", str(log))
    assert session["configuration"] == config and session["outcome"] == "exit_zero"
    assert [r["samples"] for r in session["measurements"]["records"]] == [3, 1]
    with pytest.raises(ValueError):
        restored.session("b", str(log))


def test_history_empty_and_retention(tmp_path):
    store = Telemetry(tmp_path / "measurements.sqlite3")
    for i in range(32):
        store.record("a", tmp_path / f"{i}.log", i, {}, "cancelled")
    rows = store.history("a")
    assert len(rows) == 30 and rows[-1]["started"] == 2
    data = store.session("a", rows[0]["launch"])["measurements"]
    assert not data["records"] and data["errors"] and data["limited"]


def test_viewer_selects_metrics_and_draws(tmp_path, monkeypatch):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    app = QApplication.instance() or QApplication([])
    store = Telemetry(tmp_path / "db")
    log = tmp_path / "launch.log"
    folder = log.with_suffix(".mangohud")
    folder.mkdir()
    (folder / "one.csv").write_bytes(CSV)
    store.record("a", log, 1, {"runner": "/proton"}, "exit_zero")
    dialog = TelemetryDialog(None, store.session("a", str(log)), True)
    dialog.show()
    app.processEvents()
    dialog.metrics.setCurrentText("gpu_load")
    assert dialog.plot.points == [(0.1, 80), (0.2, 90), (0.3, 100)]
    assert "fps: mean 60.00" in dialog.output.toPlainText()
    assert not dialog.plot.grab().isNull()
    dialog.close()
    app.processEvents()
