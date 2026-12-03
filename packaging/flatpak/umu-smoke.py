"""Probe upstream UMU and multilib without downloading a game runtime."""
import configparser
import os
import shutil
import subprocess
from pathlib import Path

from gameunfold.hardware.diagnostics import libraries_32

assert Path("/.flatpak-info").is_file()
assert os.environ.get("container") == "flatpak"
assert shutil.which("umu-run") == "/app/bin/umu-run"
umu = Path("/app/libexec/gameunfold/umu-run")
assert umu.is_file()
version = subprocess.check_output(
    ["/app/bin/umu-run", "--version"], text=True, stderr=subprocess.STDOUT, timeout=20,
)
assert "umu-launcher version 1.4.4" in version, version
print(version.strip(), flush=True)
print("PASS: upstream UMU zipapp starts inside Flatpak", flush=True)

info = configparser.ConfigParser()
info.read("/.flatpak-info")
extensions = info.get("Instance", "app-extensions", fallback="")
assert "org.freedesktop.Platform.Compat.i386=" in extensions, extensions
root = Path("/app/lib/i386-linux-gnu")
loader = root / "ld-linux.so.2"
libc = root / "libc.so.6"
for path in (loader, libc):
    with path.open("rb") as handle:
        header = handle.read(20)
    assert header[:5] == b"\x7fELF\x01" and header[18:20] == b"\x03\x00", path
version = subprocess.check_output(
    [str(loader), "--library-path", str(root), str(libc)],
    text=True, stderr=subprocess.STDOUT, timeout=20,
)
assert "GNU C Library" in version, version
print(version.splitlines()[0], flush=True)
print("PASS: real 32-bit glibc execution", flush=True)
gl_root = root / "GL"
roots = (root, *sorted(gl_root.glob("*/lib")))
print("32-bit graphics ELF libraries:", ", ".join(libraries_32(roots)) or "none")
print("Mounted app extensions:", extensions)
print("GL32/DRI rendering and Proton launch: not verified")
