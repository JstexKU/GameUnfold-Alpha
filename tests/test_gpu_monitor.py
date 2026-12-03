import json
import os

import pytest

from gameunfold.graphics import monitor
from gameunfold.graphics.monitor import (
    Evidence,
    Metrics,
    Monitor,
    Process,
    Sample,
    drm_evidence,
    nvidia_evidence,
    nvidia_metrics,
    process_stat,
    session_processes,
    sysfs_metrics,
    verdict,
)
from gameunfold.graphics.simulation import AMD, NVIDIA
from gameunfold.hardware.diagnostics import CommandResult


def fake_process(proc, pid, parent, session, start):
    path = proc / str(pid)
    path.mkdir(parents=True, exist_ok=True)
    fields = ["S", str(parent), str(pid), str(session)] + ["0"] * 15 + [str(start)]
    (path / "stat").write_text(f"{pid} (name ) spaces) " + " ".join(fields))
    return Process(pid, parent, session, start)


def test_session_and_descendants(tmp_path):
    root = fake_process(tmp_path, 100, 1, 100, 20)
    same = fake_process(tmp_path, 101, 100, 100, 21)
    nested = fake_process(tmp_path, 102, 101, 102, 22)
    fake_process(tmp_path, 50, 1, 50, 2)
    fake_process(tmp_path, 51, 1, 100, 2)
    assert process_stat(tmp_path / "100") == root
    assert session_processes(tmp_path, root) == {100: root, 101: same, 102: nested}
    fake_process(tmp_path, 100, 1, 100, 30)
    assert session_processes(tmp_path, root) == {}


def test_nvidia_graphics_not_compute_or_desktop():
    indices, metrics = nvidia_metrics(
        "0, 00000000:01:00.0, NVIDIA RTX, 80, 2048, 12288, 61\n"
        "1, 00000000:05:00.0, Other, [N/A], 0, 8192, [N/A]\n"
    )
    assert metrics[0] == Metrics(NVIDIA.pci, "NVIDIA RTX", 80, 2048, 12288, 61)
    assert metrics[1].load is None and metrics[1].temperature is None
    output = "# gpu pid type sm mem command\n0 100 G 10 3 game\n0 101 C 5 2 compute\n"
    output += "1 102 C+G - - game2\n0 999 G 10 3 desktop\n0 - - - - -\n"
    assert nvidia_evidence(output, indices, {100, 101, 102}) == {
        Evidence(NVIDIA.pci, 100, "nvidia-graphics-context"),
        Evidence("0000:05:00.0", 102, "nvidia-graphics-context"),
    }


def test_drm_requires_render_evidence(tmp_path):
    folder = tmp_path / "100/fdinfo"
    folder.mkdir(parents=True)
    (folder / "1").write_text(f"drm-pdev: {AMD.pci}\ndrm-engine-render: 0 ns\n")
    (folder / "2").write_text(f"drm-pdev: {AMD.pci}\ndrm-engine-compute: 10 ns\n")
    assert drm_evidence(tmp_path, {100}, {AMD.pci}) == set()
    (folder / "3").write_text(f"drm-pdev: {AMD.pci}\ndrm-engine-gfx: 25 ns\n")
    (folder / "4").write_text(f"drm-pdev: {AMD.pci}\ndrm-engine-gfx: 25 ns\n")
    assert drm_evidence(tmp_path, {100}, {AMD.pci}) == {
        Evidence(AMD.pci, 100, "drm-render-counter")
    }


def test_sysfs_metrics(tmp_path):
    folder = tmp_path / "bus/pci/devices" / AMD.pci
    folder.mkdir(parents=True)
    assert sysfs_metrics(AMD, tmp_path).load is None
    (folder / "gpu_busy_percent").write_text("45\n")
    (folder / "mem_info_vram_used").write_text(str(512 * 1024**2))
    (folder / "mem_info_vram_total").write_text(str(4096 * 1024**2))
    sensor = folder / "hwmon/hwmon1"
    sensor.mkdir(parents=True)
    (sensor / "temp1_input").write_text("51000")
    assert sysfs_metrics(AMD, tmp_path) == Metrics(AMD.pci, AMD.name, 45, 512, 4096, 51)


@pytest.mark.parametrize("expected,observed,result", [
    (NVIDIA.pci, set(), "unknown"),
    (NVIDIA.pci, {NVIDIA.pci}, "matched"),
    (NVIDIA.pci, {AMD.pci}, "other"),
    (NVIDIA.pci, {AMD.pci, NVIDIA.pci}, "multiple"),
    (None, {AMD.pci}, "observed"),
])
def test_verdict(expected, observed, result):
    assert verdict(expected, observed) == result


def test_sample_does_not_attribute_load_without_process(tmp_path, monkeypatch):
    proc = tmp_path / "proc"
    root = fake_process(proc, 100, 1, 100, 1)
    fake_process(proc, 999, 1, 999, 1)

    def run(args, timeout):
        assert timeout > 0
        if "pmon" in args:
            return CommandResult("ok", "0 999 G 80 5 desktop")
        return CommandResult("ok", "0, 00000000:01:00.0, RTX, 90, 600, 1000, 70")

    monkeypatch.setattr(monitor, "run", run)
    item = monitor.sample(root, (NVIDIA,), NVIDIA.pci, proc, tmp_path)
    assert item.metrics[0].load == 90
    assert item.status == "unknown"
    assert not item.evidence


def test_sample_pid_reuse_is_ignored(tmp_path, monkeypatch):
    proc = tmp_path / "proc"
    root = fake_process(proc, 100, 1, 100, 1)
    fake_process(proc, 101, 100, 100, 2)

    def run(args, timeout):
        if "pmon" in args:
            fake_process(proc, 101, 100, 100, 20)
            return CommandResult("ok", "0 101 G 20 5 game")
        return CommandResult("ok", "0, 00000000:01:00.0, RTX, 20, 600, 1000, 70")

    monkeypatch.setattr(monitor, "run", run)
    assert monitor.sample(root, (NVIDIA,), NVIDIA.pci, proc, tmp_path).status == "unknown"


def test_history_peaks_private_report(tmp_path, monkeypatch):
    monkeypatch.setattr(monitor, "process_stat", lambda _path: None)
    path = tmp_path / "report.json"
    worker = Monitor(os.getpid(), (NVIDIA,), NVIDIA.pci, path, [].append)
    for i in range(125):
        evidence = (Evidence(NVIDIA.pci, 10, "test"),) if i == 0 else ()
        item = Sample(i, (Metrics(NVIDIA.pci, "GPU", 99 if i == 0 else 10),),
                      evidence, "matched" if evidence else "unknown", "ok")
        worker.add(item)
    worker.start()
    report = worker.finish()
    assert report["samples"] == 125
    assert len(report["history"]) == 120
    assert report["peaks"][NVIDIA.pci]["load"] == 99
    assert report["status"] == "matched"
    assert json.loads(path.read_text())["observed"] == [NVIDIA.pci]
    assert path.stat().st_mode & 0o777 == 0o600


def test_hybrid_sample_reports_both_adapters(tmp_path, monkeypatch):
    proc = tmp_path / "proc"
    root = fake_process(proc, 100, 1, 100, 1)
    fake_process(proc, 101, 100, 101, 2)
    folder = proc / "101/fdinfo"
    folder.mkdir()
    (folder / "1").write_text(f"drm-pdev: {AMD.pci}\ndrm-engine-render: 20 ns\n")

    def run(args, timeout):
        if "pmon" in args:
            return CommandResult("ok", "0 101 G 20 5 game")
        return CommandResult("ok", "0, 00000000:01:00.0, RTX, 20, 600, 1000, 70")

    monkeypatch.setattr(monitor, "run", run)
    item = monitor.sample(root, (AMD, NVIDIA), NVIDIA.pci, proc, tmp_path)
    assert item.status == "multiple"
    assert {e.pci for e in item.evidence} == {AMD.pci, NVIDIA.pci}


def test_nvidia_missing_temperature_preserves_sysfs(tmp_path, monkeypatch):
    proc = tmp_path / "proc"
    root = fake_process(proc, 100, 1, 100, 1)
    sensor = tmp_path / "bus/pci/devices" / NVIDIA.pci / "hwmon/hwmon0"
    sensor.mkdir(parents=True)
    (sensor / "temp1_input").write_text("62000")

    def run(args, timeout):
        if "pmon" in args:
            return CommandResult("ok", "")
        return CommandResult("ok", "0, 00000000:01:00.0, RTX, 80, 600, 1000, [N/A]")

    monkeypatch.setattr(monitor, "run", run)
    result = monitor.sample(root, (NVIDIA,), NVIDIA.pci, proc, tmp_path)
    assert result.metrics[0].temperature == 62
    assert result.metrics[0].load == 80
    assert result.status == "unknown"


def test_nvidia_fractional_temperature_and_invalid_readings():
    for value, expected in (
        ("42.43", 42.43),
        ("61", 61.0),
        (" [N/A] ", None),
        ("NaN", None),
        ("inf", None),
        ("invalid", None),
    ):
        _, readings = nvidia_metrics(f"0, 00000000:01:00.0, RTX, 80, 600, 1000, {value}")
        assert readings[0].temperature == expected
        assert readings[0].load == 80
