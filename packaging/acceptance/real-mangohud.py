"""Observe real MangoHud Vulkan loading, frame pacing and recording in a disposable X11 session."""
import csv
import os
import shutil
import statistics
import threading
import time
from pathlib import Path

from gameunfold.runners.launch import build_launch, execute
from gameunfold.runners.overlay import Overlay, tool_status

assert os.geteuid() != 0
assert not Path("/dev/dri").exists(), "Do not expose physical GPU devices"
root = Path.home() / "mangohud-probe"
root.mkdir()
assert tool_status()["mangohud"]
cube = shutil.which("vkcube")
assert cube
fixture = root / "bin"
fixture.mkdir()
umu = fixture / "umu-run"
# Only UMU is replaced. Actual vkcube, Vulkan driver and MangoHud remain unmodified.
umu.write_text(f'#!/bin/sh\nshift\nexec "{cube}" "$@"\n')
umu.chmod(0o700)
os.environ["PATH"] = str(fixture) + os.pathsep + os.environ["PATH"]
exe = root / "fixture.exe"
exe.write_bytes(b"MZ synthetic fixture, never executed")
runner = root / "proton"
(runner / "files/bin").mkdir(parents=True)
(runner / "proton").write_text("#!/bin/sh\nexit 1\n")
(runner / "proton").chmod(0o700)
(runner / "files/bin/wine").touch()
output = root / "recordings"
frames = 240


def probe(label, **kwargs):
    print(f"Starting scenario: {label}", flush=True)
    plan = build_launch(
        exe, runner, root / "prefixes", (), preference="system",
        arguments=("--c", str(frames), "--present_mode", "0"), **kwargs,
    )
    assert plan.command[0] == str(umu)
    assert ("MANGOHUD" in plan.environment) == bool(kwargs.get("mangohud"))
    assert "MANGOHUD_CONFIGFILE" not in plan.environment
    observed = set()
    stop = threading.Event()
    monitor = None

    def observe(pid):
        while not stop.is_set():
            try:
                maps = Path(f"/proc/{pid}/maps").read_text()
            except (OSError, ProcessLookupError):
                break
            for line in maps.splitlines():
                if "libvulkan_lvp.so" in line or "libMangoHud.so" in line:
                    observed.add(line.split()[-1])
            stop.wait(0.01)

    def started(pid):
        nonlocal monitor
        print(f"{label}: supervised PID {pid}", flush=True)
        monitor = threading.Thread(target=observe, args=(pid,), daemon=True)
        monitor.start()

    log = root / f"{label}.log"
    start = time.monotonic()
    try:
        code = execute(
            plan, root / "managed", log, lambda: time.monotonic() - start >= 90, started,
            prepare=(lambda: output.mkdir(mode=0o700)) if label == "recorded" else None,
        )
    finally:
        stop.set()
        if monitor is not None:
            monitor.join(timeout=2)
    elapsed = time.monotonic() - start
    print(log.read_text(errors="replace"), flush=True)
    print(label, "seconds:", elapsed, "mapped libraries:", sorted(observed), flush=True)
    assert code == 0
    assert any("libvulkan_lvp.so" in path for path in observed), observed
    assert any("libMangoHud.so" in path for path in observed) == bool(kwargs.get("mangohud"))
    return elapsed


baseline = probe("disabled")
assert not output.exists()
assert frames / baseline > 40, "Software rendering baseline too slow to establish a 30 FPS cap"
overlay = Overlay(enabled=True, position="top-right", font_size=24,
                  metrics=("fps", "frametime"), record=True)
capped = probe("recorded", mangohud=True, fps_limit=30, overlay=overlay, overlay_output=output)
assert capped >= frames / 35, capped
assert capped > baseline * 1.15, (baseline, capped)
files = sorted(output.glob("*.csv"))
assert files, "MangoHud did not generate a CSV recording"
samples = []
for path in files:
    with path.open(encoding="utf-8", errors="replace") as handle:
        rows = list(csv.reader(handle))
    for index, row in enumerate(rows):
        headers = [field.strip().lower() for field in row]
        if "fps" not in headers:
            continue
        fps = headers.index("fps")
        for sample in rows[index + 1:]:
            if len(sample) > fps:
                try:
                    value = float(sample[fps])
                except ValueError:
                    continue
                if value > 0:
                    samples.append(value)
        break
assert len(samples) >= 5, samples
median = statistics.median(samples)
print("Recorded samples:", len(samples), "median FPS:", median, flush=True)
assert 15 <= median <= 35, median
# The separate hidden-HUD configuration must also reach the real Vulkan layer.
hidden = probe("hidden", mangohud=True, fps_limit=30, show_hud=False)
assert hidden >= frames / 35, hidden
assert sorted(output.glob("*.csv")) == files
print("PASS: actual MangoHud Vulkan layer, FPS cap and local CSV recording")
