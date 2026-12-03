"""Validate the staged Arch package without installing it on the host."""
import argparse
import subprocess
import sys
import tempfile
from pathlib import Path, PurePosixPath

REQUIRED_DEPENDENCIES = frozenset({
    "python>=3.12", "pyside6>=6.8", "shiboken6", "qt6-svg", "qt6-wayland",
    "umu-launcher", "libtorrent-rasterbar",
})
METADATA = frozenset({".PKGINFO", ".BUILDINFO", ".MTREE"})


def validate_manifest(names):
    files = set()
    for name in names:
        path = PurePosixPath(name)
        if path.is_absolute() or ".." in path.parts:
            raise ValueError(f"Unsafe package entry: {name}")
        if not path.parts:
            continue
        normalized = str(path)
        if normalized not in METADATA and path.parts[0] != "usr":
            raise ValueError(f"Unexpected package entry: {name}")
        files.add(normalized)
    # Arch package paths refer to distro Python, not the test runner venv.
    purelib = Path(f"usr/lib/python{sys.version_info.major}.{sys.version_info.minor}/site-packages")
    required = {
        *METADATA,
        "usr/bin/gameunfold",
        "usr/share/applications/gameunfold.desktop",
        "usr/share/icons/hicolor/scalable/apps/gameunfold.svg",
        str(purelib / "gameunfold/ui/app.py"),
        str(purelib / "gameunfold/assets/gameunfold.svg"),
        str(purelib / "gameunfold/assets/compact.svg"),
    }
    if missing := required - files:
        raise ValueError(f"Missing package entries: {sorted(missing)}")
    return purelib


def validate_metadata(text, version):
    values = {}
    for line in text.splitlines():
        if " = " in line and not line.startswith("#"):
            key, value = line.split(" = ", 1)
            values.setdefault(key, []).append(value)
    for key, expected in (
        ("pkgname", "gameunfold"), ("pkgver", f"{version}-1"), ("arch", "x86_64"),
    ):
        if values.get(key) != [expected]:
            raise ValueError(f"Unexpected {key}: {values.get(key)}")
    if missing := REQUIRED_DEPENDENCIES - set(values.get("depend", ())):
        raise ValueError(f"Missing dependencies: {sorted(missing)}")


def validate(package, version):
    names = subprocess.check_output(["bsdtar", "-tf", str(package)], text=True).splitlines()
    purelib = validate_manifest(names)
    with tempfile.TemporaryDirectory(prefix="gu-package-check-") as directory:
        root = Path(directory)
        subprocess.run(
            ["bsdtar", "-xf", str(package), "-C", str(root), "--no-same-owner"],
            check=True,
        )
        validate_metadata((root / ".PKGINFO").read_text(encoding="utf-8"), version)
        desktop = root / "usr/share/applications/gameunfold.desktop"
        desktop_text = desktop.read_text(encoding="utf-8").splitlines()
        if not {"Exec=gameunfold", "Exec=gameunfold --handheld", "Icon=gameunfold"} <= set(desktop_text):
            raise ValueError("Desktop entry is incomplete")
        subprocess.run(["desktop-file-validate", str(desktop)], check=True)
        icon = root / "usr/share/icons/hicolor/scalable/apps/gameunfold.svg"
        if icon.read_bytes() != (root / purelib / "gameunfold/assets/gameunfold.svg").read_bytes():
            raise ValueError("Packaged desktop and application icons differ")
        entry = root / "usr/bin/gameunfold"
        if not entry.stat().st_mode & 0o111:
            raise ValueError("Console entry point is not executable")
        if entry.read_text(encoding="utf-8").splitlines()[0] not in (
            "#!/usr/bin/python", "#!/usr/bin/python3",
        ):
            raise ValueError("Entry point does not use distribution Python")
        subprocess.run(
            [sys.executable, "-I", "-c", """
import sys
from pathlib import Path
from importlib.metadata import version

site = Path(sys.argv[1])
sys.path.insert(0, str(site))
import gameunfold.ui.app as app
import libtorrent
from gameunfold.hardware.readiness import discover_readiness
from PySide6.QtWidgets import QApplication

assert Path(app.__file__).is_relative_to(site)
assert version("gameunfold") == sys.argv[2]
application = QApplication([])
assert not app.application_icon().isNull()
assert callable(app.main)
checks = {check.key: check for check in discover_readiness()}
assert checks["umu"].status == checks["torrent"].status == "found", checks
print("Feature prerequisites:", checks)
print("Staged package imports:", app.__file__, libtorrent.__file__)
""", str(root / purelib), version],
            check=True,
        )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("package", type=Path)
    parser.add_argument("version")
    args = parser.parse_args()
    validate(args.package.resolve(strict=True), args.version)


if __name__ == "__main__":
    main()
