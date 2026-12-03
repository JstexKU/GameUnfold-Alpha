"""Read-only Flatpak runtime smoke; no real games or host escape."""
import ctypes
import importlib.metadata as md
import json
import sys
import tempfile
import zipfile
from pathlib import Path

import libtorrent
from PySide6.QtCore import qVersion
from PySide6.QtGui import QImage
from PySide6.QtNetwork import QSslSocket
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import QApplication

from gameunfold.downloads.extract import extract
from gameunfold.hardware.readiness import discover_readiness
from gameunfold.ui import app

assert Path("/.flatpak-info").is_file()
assert Path(app.__file__).is_relative_to("/app")
assert Path(libtorrent.__file__).is_relative_to("/app")
assert sys.version_info[:2] == (3, 13)
application = QApplication([])
assert not app.application_icon().isNull()
assert QSvgRenderer
site = Path("/app/lib/python3.13/site-packages")
versions = {}
for dist in md.distributions(path=[str(site)]):
    name = dist.metadata["Name"].lower().replace("_", "-")
    assert name not in versions, name
    versions[name] = dist.version
assert set(versions) == {
    "gameunfold", "pyside6-essentials", "shiboken6", "libtorrent", "setuptools", "wheel",
}, versions
assert versions["pyside6-essentials"] == versions["shiboken6"] == qVersion() == "6.12.0"
assert not (site / "PySide6/Qt/plugins/imageformats/libqpdf.so").exists()
manifest = json.loads(Path("/app/share/gameunfold/qt-pruning-manifest.json").read_text())
assert len(manifest) == 148 and all(not (site / name).exists() for name in manifest)
assert QSslSocket.supportsSsl()
for name in ("libgssapi_krb5.so.2", "libkrb5.so.3", "libk5crypto.so.3", "libkrb5support.so.0"):
    assert (Path("/app/lib") / name).is_file(), name
    ctypes.CDLL(name)
for notice in ("README", "NOTICE"):
    assert (Path("/app/share/licenses/mit-kerberos") / notice).stat().st_size > 0
assert not Path("/app/sbin/krb5kdc").exists()
assert not Path("/app/sbin/kadmind").exists()
krb_maps = {
    line.split()[-1] for line in Path("/proc/self/maps").read_text().splitlines()
    if any("/" + name in line for name in ("libgssapi_krb5.so", "libkrb5.so",
                                          "libk5crypto.so", "libkrb5support.so"))
}
assert krb_maps and all(Path(path).resolve().is_relative_to("/app/lib") for path in krb_maps), krb_maps
print("PASS: bundled MIT Kerberos client libraries and notices; no KDC daemons")
with tempfile.TemporaryDirectory(prefix="gu-flatpak-qt-") as folder:
    path = Path(folder) / "image.png"
    image = QImage(16, 16, QImage.Format.Format_RGB32)
    image.fill(0xff123456)
    assert image.save(str(path), "PNG") and not QImage(str(path)).isNull()
qt_maps = {
    line.split()[-1] for line in Path("/proc/self/maps").read_text().splitlines()
    if "/libQt6" in line and ".so" in line
}
assert qt_maps and all(Path(path).resolve().is_relative_to(site) for path in qt_maps), qt_maps
print("PASS: Flatpak Essentials-only Qt payload, PNG and Qt SSL capability")
checks = {check.key: check for check in discover_readiness()}
for name in ("torrent", "archive", "controller"):
    assert checks[name].status == "found", checks[name]
ctypes.CDLL("libarchive.so.13")
ctypes.CDLL("libSDL2-2.0.so.0")
with tempfile.TemporaryDirectory(prefix="gu-flatpak-") as folder:
    source = Path(folder) / "fixture.zip"
    with zipfile.ZipFile(source, "w") as archive:
        archive.writestr("demo.txt", "flatpak")
    result = extract([source], Path(folder))
    assert (result / "demo.txt").read_text() == "flatpak"
print("Python:", sys.version)
print("Qt:", qVersion())
print("PASS: Flatpak runtime, native bindings and ZIP extraction")
