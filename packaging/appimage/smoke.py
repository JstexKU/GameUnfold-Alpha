"""Verify the portable runtime without launching a game."""
import ctypes
import importlib.metadata as md
import json
import os
import ssl
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

root = Path(sys.argv[1]).resolve()
print("Python executable:", sys.executable, flush=True)
print("Python module paths:", sys.path, flush=True)
assert Path(sys.executable).resolve().is_relative_to(root)
assert Path(sys.prefix).resolve().is_relative_to(root)
assert all(p and Path(p).resolve().is_relative_to(root) for p in sys.path), sys.path

import libtorrent
from PySide6.QtCore import QCoreApplication, QProcess, qVersion
from PySide6.QtGui import QFontDatabase, QImage
from PySide6.QtNetwork import QSslSocket
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import QApplication

from gameunfold.downloads.extract import extract
from gameunfold.graphics.simulation import AMD
from gameunfold.hardware.diagnostics import run as diagnostic_run
from gameunfold.hardware.readiness import discover_readiness
from gameunfold.runners.launch import build_launch, execute
from gameunfold.ui import app

assert Path(libtorrent.__file__).resolve().is_relative_to(root)
assert Path(app.__file__).resolve().is_relative_to(root)
application = QApplication([])
assert not app.application_icon().isNull()
assert QSvgRenderer
site = root / "usr/lib/python3.12/site-packages"
versions = {dist.metadata["Name"].lower().replace("_", "-"): dist.version
            for dist in md.distributions(path=[str(site)])}
assert set(versions) == {"gameunfold", "pyside6-essentials", "shiboken6"}, versions
assert versions["pyside6-essentials"] == versions["shiboken6"] == qVersion() == "6.12.0"
manifest = json.loads((root / "usr/share/gameunfold/qt-pruning-manifest.json").read_text())
assert all(not (site / name).exists() for name in manifest), "Unexpected pruned Qt file"
assert QSslSocket.supportsSsl()
with tempfile.TemporaryDirectory(prefix="gu-qt-image-") as folder:
    path = Path(folder) / "image.png"
    image = QImage(16, 16, QImage.Format.Format_RGB32)
    image.fill(0xff123456)
    assert image.save(str(path), "PNG") and not QImage(str(path)).isNull()
print("PASS: actual Essentials-only Qt payload, PNG and Qt SSL capability", flush=True)
assert all(Path(p).resolve().is_relative_to(root) for p in QCoreApplication.libraryPaths())
# Test both default absence and preservation of explicitly supplied host values.
keys = ("LD_LIBRARY_PATH", "PYTHONHOME", "PYTHONPATH", "PYTHONNOUSERSITE", "QT_PLUGIN_PATH")
expected = {
    "LD_LIBRARY_PATH": "/nonexistent-host-lib",
    "PYTHONHOME": "/nonexistent-host-python",
    "PYTHONPATH": "/nonexistent-host-python",
    "PYTHONNOUSERSITE": "",
    "QT_PLUGIN_PATH": "/nonexistent-host-qt",
} if os.environ.get("GU_PORTABLE_ENV_TEST") == "1" else {}
for key in keys:
    if expected:
        assert os.environ.get(key) == expected[key], key
    else:
        assert str(root) not in os.environ.get(key, ""), key
assert not any(k.startswith("GU_BOOT_") for k in os.environ)
# Verify the bundled SSL implementation uses current system trust, offline.
context = ssl.create_default_context()
assert context.verify_mode == ssl.CERT_REQUIRED
assert context.check_hostname
assert context.cert_store_stats()["x509_ca"] > 0, ssl.get_default_verify_paths()
cert_file = os.environ.get("SSL_CERT_FILE")
if cert_file:
    assert not Path(cert_file).resolve().is_relative_to(root)
print("PASS: verified TLS context with host CA certificates", ssl.get_default_verify_paths())

def verify_child(output):
    values = dict(line.split("=", 1) for line in output.splitlines() if "=" in line)
    for key in keys:
        assert values.get(key) == os.environ.get(key), key
        assert str(root) not in values.get(key, ""), key
    assert not any(k.startswith("GU_BOOT_") for k in values)
verify_child(subprocess.check_output(["/usr/bin/env"], text=True, timeout=10))
diagnostic = diagnostic_run(["/usr/bin/env"])
assert diagnostic.status == "ok", diagnostic
verify_child(diagnostic.output)
child = QProcess()
child.start("/usr/bin/env", [])
assert child.waitForFinished(10000) and child.exitCode() == 0
verify_child(bytes(child.readAllStandardOutput()).decode())
print("PASS: subprocess, diagnostics and Qt child host environment")

# Exercise real launch construction/execution with harmless host-side
# executable doubles, not Wine, real wrappers, or an actual game.
with tempfile.TemporaryDirectory(prefix="gu-host-tools-") as folder:
    tools = Path(folder)
    runner = tools / "GE-Proton-test"
    (runner / "files/bin").mkdir(parents=True)
    (runner / "files/bin/wine").touch()
    (runner / "proton").touch()
    (runner / "proton").chmod(0o755)
    game = tools / "fixture.exe"
    game.write_bytes(b"MZfixture")
    scripts = {
        "umu-run": '#!/bin/sh\n/usr/bin/env\n',
        "gamemoderun": '#!/bin/sh\necho GAME_MODE_DOUBLE\nexec "$@"\n',
        "mangohud": '#!/bin/sh\nexit 0\n',
        "bwrap": '#!/bin/sh\necho BWRAP_DOUBLE\nwhile [ "$1" != -- ]; do shift; done\nshift\nexec "$@"\n',
    }
    for name, script in scripts.items():
        path = tools / name
        path.write_text(script)
        path.chmod(0o700)
    original_path = os.environ["PATH"]
    try:
        os.environ["PATH"] = str(tools) + os.pathsep + original_path
        plan = build_launch(
            game, runner, tools / "prefixes", (AMD,),
            gamemode=True, mangohud=True, isolate_processes=True,
        )
        assert not set(keys) & plan.environment.keys()
        assert plan.environment["MANGOHUD"] == "1"
        assert plan.environment["PROTONPATH"] == str(runner)
        assert plan.command[0] == str(tools / "bwrap")
        log = tools / "launch.log"
        assert execute(plan, tools / "managed", log, lambda: False, lambda _: None) == 0
        output = log.read_text()
        assert "GAME_MODE_DOUBLE" in output and "BWRAP_DOUBLE" in output
        assert "MANGOHUD=1" in output and "PROTONPATH=" in output
        assert not any(key + "=" in output for key in keys)
    finally:
        os.environ["PATH"] = original_path
print("PASS: simulated UMU, GameMode, MangoHud and Bubblewrap launch integration")
if os.environ.get("GU_PORTABLE_REQUIRE_FONTS") == "1":
    assert QFontDatabase.families(), "No usable Qt font families"
    print("PASS: Qt font discovery")
checks = {item.key: item for item in discover_readiness()}
for key in ("torrent", "archive", "controller"):
    assert checks[key].status == "found", checks[key]
with tempfile.TemporaryDirectory(prefix="gu-archive-smoke-") as folder:
    source = Path(folder) / "fixture.zip"
    with zipfile.ZipFile(source, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("demo/game.txt", b"portable archive smoke")
    output = extract([source], Path(folder))
    assert (output / "demo/game.txt").read_bytes() == b"portable archive smoke"
    print("PASS: actual ZIP extraction")
for name in ("libarchive.so.13", "libSDL2-2.0.so.0"):
    ctypes.CDLL(name)
maps = Path("/proc/self/maps").read_text().splitlines()
qt_maps = {line.split()[-1] for line in maps if "/libQt6" in line and ".so" in line}
assert qt_maps and all(Path(path).resolve().is_relative_to(root) for path in qt_maps), qt_maps
for name in ("libarchive.so", "libSDL2-2.0.so", "libtorrent-rasterbar.so"):
    matches = [line.split()[-1] for line in maps if name in line]
    assert matches and all(Path(p).is_relative_to(root) for p in matches), matches
print("Python:", sys.version)
print("Qt:", qVersion())
print("PASS: relocated bundled Python, Qt and native bindings")
