"""Verify the distro UMU import identity and a real isolated Windows launch."""
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

from gameunfold.runners import umu
from gameunfold.runners.launch import build_launch, execute
from gameunfold.storage.paths import Paths


def main():
    root, runner, game = (Path(arg).resolve(strict=True) for arg in sys.argv[1:])
    assert root.is_dir() and not any(root.iterdir())
    assert runner.is_relative_to(root.parent) and game.is_relative_to(root.parent)
    for key in ("HOME", "XDG_CONFIG_HOME", "XDG_DATA_HOME", "XDG_CACHE_HOME",
                "XDG_STATE_HOME", "XDG_RUNTIME_DIR"):
        folder = root / key.lower()
        folder.mkdir(mode=0o700)
        os.environ[key] = str(folder)
    os.environ.pop("DBUS_SESSION_BUS_ADDRESS", None)
    os.environ.pop("PYTHONPATH", None)
    os.environ.pop("PYTHONHOME", None)
    os.environ["PYTHONNOUSERSITE"] = "1"
    system = shutil.which("umu-run")
    assert system == "/usr/bin/umu-run", system
    probe = subprocess.check_output(
        ["/usr/bin/python3", "-c",
         "import urllib3, json; print(json.dumps({'version': urllib3.__version__, 'file': urllib3.__file__}))"],
        text=True, timeout=30,
    )
    imported = json.loads(probe)
    assert imported["version"] == "2.8.0", imported
    owner = subprocess.check_output(["pacman", "-Qqo", imported["file"]], text=True, timeout=15).strip()
    assert owner == "python-urllib3", owner
    print("SYSTEM IMPORT", json.dumps(imported), "OWNER", owner, flush=True)
    env = dict(os.environ, PYTHONVERBOSE="1")
    version = subprocess.run([system, "--version"], env=env, capture_output=True,
                             text=True, timeout=60, check=True)
    # Verbose import log provides direct evidence from UMU itself, not just a
    # separate Python interpreter. Match its loaded module path.
    print("SYSTEM UMU", version.stdout.strip(), flush=True)
    assert "1.4.3" in version.stdout
    lines = [line for line in version.stderr.splitlines() if "urllib3" in line]
    print("UMU IMPORT TRACE", "\n".join(lines[:30]), flush=True)
    assert any(imported["file"] in line for line in lines), "No exact urllib3 import trace"
    assert umu.selected_version() == "system" and umu.resolve_umu() == system
    paths = Paths.discover()
    paths.prepare()
    prefix = root / "prefix"
    marker = game.parent / "launch-result.txt"
    assert not marker.exists() and not prefix.exists()
    plan = build_launch(game, runner, paths.data / "prefixes", (), "system",
                        persistent_prefix=prefix)
    assert plan.command == (system, str(game))
    log = root / "launch.log"
    started = []
    deadline = time.monotonic() + 1500
    try:
        code = execute(plan, root / "runtime-lock", log,
                       lambda: time.monotonic() >= deadline, started.append)
    finally:
        if log.is_file():
            print(log.read_text(errors="replace"), flush=True)
    assert code == 0 and started
    assert marker.read_text(encoding="ascii") == "GU_GAMEUNFOLD_LAUNCH_OK"
    assert time.monotonic() < deadline
    print("PASS: real Windows PE through system UMU with observed urllib3 2.8.0", flush=True)


if __name__ == "__main__":
    main()
