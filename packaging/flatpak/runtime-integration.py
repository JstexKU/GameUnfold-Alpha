"""Real upstream runtime acceptance, not a simulated Proton launch."""
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

from gameunfold.graphics.simulation import AMD
from gameunfold.runners.launch import build_launch, execute, inherited_environment
from gameunfold.storage.paths import Paths

assert Path("/.flatpak-info").is_file()
mode = sys.argv[1]
root = Path(sys.argv[2]).resolve(strict=True)
assert root.is_dir()
assert mode in ("online", "offline")
umu = "/app/libexec/gameunfold/umu-run"
# Avoid upstream debug logging of unrelated CI environment variables.
env = inherited_environment(os.environ)
env["container"] = "flatpak"
env.update({
    "UMU_FOLDERS_PATH": str(root / "components"),
    "WINEPREFIX": str(root / "prefix"),
    "GAMEID": "umu-default",
    "UMU_HTTP_TIMEOUT": "30",
    "UMU_HTTP_RETRIES": "2",
    "UMU_RUNTIME_UPDATE": "0" if mode == "offline" else "1",
})
(root / "components").mkdir(exist_ok=True)
(root / "prefix").mkdir(exist_ok=True)


def run(label, args, overrides, timeout, marker):
    print(f"BEGIN {label}: {mode}", flush=True)
    # Check the output marker as well as exit status: a successful download
    # or an early exit is not evidence that the inner process actually ran.
    result = subprocess.run(
        [sys.executable, umu, *args],
        env={**env, **overrides}, cwd=root, stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT, text=True, errors="replace", timeout=timeout,
        check=False,
    )
    print(result.stdout, flush=True)
    if result.returncode or not any(line.strip() == marker for line in result.stdout.splitlines()):
        raise RuntimeError(f"{label} failed: exit={result.returncode}, marker missing or error")
    print(f"PASS: {label} ({mode})", flush=True)


# First prove actual Steam Linux Runtime execution without Wine.
run(
    "Pressure Vessel",
    ["/bin/sh", "-c", "printf '%s\\n' GU_PRESSURE_VESSEL_OK; test -e /run/pressure-vessel || test -e /run/host"],
    {"PROTONPATH": "umu-sniper"},
    900 if mode == "online" else 120,
    "GU_PRESSURE_VESSEL_OK",
)
# Use Proton's built-in Windows command interpreter, not a third-party game.
# Reuse the exact selected tool for the offline run.
selection = root / "selected-proton.txt"
if mode == "online":
    proton = str((root / "components/Steam/compatibilitytools.d/GE-Proton11-14-x86_64").resolve(strict=True))
else:
    proton = selection.read_text().strip()
    candidate = Path(proton).resolve(strict=True)
    assert candidate.is_relative_to(root / "components")
    assert (candidate / "toolmanifest.vdf").is_file()
run(
    "Proton Windows cmd",
    ["cmd.exe", "/c", "echo GU_WINDOWS_CMD_OK"],
    {"PROTONPATH": proton},
    1500 if mode == "online" else 240,
    "GU_WINDOWS_CMD_OK",
)
if mode == "online":
    candidates = {
        item.parent.resolve()
        for item in (root / "components").rglob("toolmanifest.vdf")
        if (item.parent / "proton").is_file()
        and item.parent.resolve().is_relative_to(root / "components")
    }
    assert len(candidates) == 1, candidates
    selection.write_text(str(candidates.pop()) + "\n")
assert (root / "prefix" / "drive_c").is_dir() or (root / "prefix" / "pfx" / "drive_c").is_dir()
print("PASS: actual Windows prefix exists", flush=True)

# Exercise the production launch path with an independent Windows PE fixture.
paths = Paths.discover()
private_runtime = paths.data / "runtime"
assert private_runtime == Path.home() / ".var/app/io.github.JstexKU.GameUnfold/data/gameunfold/runtime"
if mode == "online":
    # Refuse to replace existing app data. The host cleanup checks ownership.
    assert not private_runtime.exists(), private_runtime
    private_runtime.parent.mkdir(parents=True, exist_ok=True)
    private_runtime.mkdir(mode=0o700)
    (private_runtime / ".gu-ci-owner").write_text(str(root))
    shutil.copytree(root / "components", private_runtime, symlinks=True, dirs_exist_ok=True)
else:
    assert (private_runtime / ".gu-ci-owner").read_text() == str(root)
runner = Path(selection.read_text().strip()).resolve(strict=True)
game_dir = root / "game-fixture"
game = game_dir / "launch-fixture.exe"
assert game.is_file()
assert os.environ.get("DISPLAY"), "X11 fixture display missing"
marker = game_dir / "launch-result.txt"
marker.unlink(missing_ok=True)
plan = build_launch(
    game, runner, paths.data / "prefixes", (AMD,),
    persistent_prefix=root / "production-prefix",
    inherited={**os.environ, "UMU_FOLDERS_PATH": "/nonexistent-host-runtime"},
)
assert plan.command[0] == "/app/bin/umu-run"
assert "UMU_FOLDERS_PATH" not in plan.environment
assert "HOST_XDG_DATA_HOME" not in plan.environment
started = []
log = root / f"production-{mode}.log"
deadline = time.monotonic() + 240
code = execute(
    plan, root / "managed-lock", log, lambda: time.monotonic() >= deadline, started.append,
)
output = log.read_text(errors="replace")
print(output, flush=True)
assert code == 0 and started, (code, started)
assert marker.read_text(encoding="ascii") == "GU_GAMEUNFOLD_LAUNCH_OK"
assert (root / "production-prefix" / "drive_c").is_dir() or (
    root / "production-prefix" / "pfx" / "drive_c"
).is_dir()
print(f"PASS: GameUnfold production launch and private runtime ({mode})", flush=True)
