"""Exercise real Flatpak permissions with disposable host fixtures."""
import shutil
import socket
import subprocess
import sys
import tempfile
from pathlib import Path

from gameunfold.graphics.simulation import AMD
from gameunfold.hardware.sandbox import is_flatpak
from gameunfold.runners.launch import build_launch
from gameunfold.runners.steam import clients
from gameunfold.storage.database import initialize
from gameunfold.storage.paths import Paths

assert is_flatpak()
assert not clients()
assert {name for _, name in socket.if_nameindex()} <= {"lo"}
mode, allowed, hidden = sys.argv[1:]
allowed, hidden = Path(allowed), Path(hidden)
assert not hidden.exists(), "Unshared host sibling is visible"
try:
    (hidden / "marker").read_text()
except OSError:
    pass
else:
    raise AssertionError("Unshared host file readable")

if mode == "default":
    assert not allowed.exists(), "Host directory exposed without explicit permission"
    private = Path.home() / ".var/app/io.github.JstexKU.GameUnfold"
    paths = Paths.discover()
    for root in (paths.config, paths.data, paths.cache, paths.state):
        assert root.resolve().is_relative_to(private.resolve()), root
        root.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix="gu-ci-", dir=root) as folder:
            marker = Path(folder) / "marker"
            marker.write_text("private")
            assert marker.read_text() == "private"
            if root == paths.data:
                initialize(Path(folder) / "library.sqlite3")
    print("PASS: private XDG paths and SQLite initialization")
    assert shutil.which("umu-run") == "/app/bin/umu-run"
    with tempfile.TemporaryDirectory(prefix="gu-plan-") as folder:
        root = Path(folder)
        proton = root / "GE-Proton-test"
        (proton / "files/bin").mkdir(parents=True)
        (proton / "files/bin/wine").touch()
        (proton / "proton").touch()
        (proton / "proton").chmod(0o755)
        game = root / "fixture.exe"
        game.write_bytes(b"MZfixture")
        plan = build_launch(game, proton, root / "prefixes", (AMD,))
        assert plan.command[0] == "/app/bin/umu-run"
        assert "UMU_FOLDERS_PATH" not in plan.environment
        assert "HOST_XDG_DATA_HOME" not in plan.environment
    print("PASS: bundled UMU selected by GameUnfold launch builder")
    spawn = shutil.which("flatpak-spawn")
    if spawn:
        result = subprocess.run(
            [spawn, "--host", "/usr/bin/true"], capture_output=True, timeout=10, check=False,
        )
        assert result.returncode != 0, "Unexpected unrestricted host execution"
    print("PASS: no host Steam dispatch or unrestricted host spawn")
elif mode == "granted":
    assert (allowed / "marker").read_text() == "selected"
    (allowed / "result").write_text("sandbox-write")
    print("PASS: explicit selected directory read/write, sibling remains private")
else:
    raise AssertionError(mode)
