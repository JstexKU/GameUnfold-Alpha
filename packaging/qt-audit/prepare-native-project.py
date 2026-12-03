"""Limit Qt dependencies only in disposable native package build copies."""
import email
import re
import runpy
import sys
import tomllib
from pathlib import Path

VERSION = "6.12.0"
EXPECTED = {"gameunfold", "pyside6-essentials", "shiboken6"}


def canonical(name):
    return re.sub(r"[-_.]+", "-", name).lower()


def prepare(root):
    scope = runpy.run_path(str(root / "packaging/qt-audit/wheel-scope.py"))
    imports = scope["modules"](root)
    if not imports or set(imports) - scope["ALLOWED"]:
        raise ValueError(f"Review native Qt dependencies: {sorted(imports)}")
    path = root / "pyproject.toml"
    original = path.read_text()
    old = 'dependencies = ["PySide6>=6.8,<7"]'
    if tomllib.loads(original)["project"]["dependencies"] != ["PySide6>=6.8,<7"]:
        raise ValueError("Review native package dependency mapping")
    if original.count(old) != 1:
        raise ValueError("Unexpected dependency declaration")
    path.write_text(original.replace(old, f'dependencies = ["PySide6-Essentials=={VERSION}"]'))
    print("Native staged dependencies: PySide6-Essentials", VERSION, sorted(imports))


def verify(site):
    versions = {}
    for path in sorted(site.glob("*.dist-info/METADATA")):
        meta = email.message_from_bytes(path.read_bytes())
        name = canonical(meta["Name"])
        if name in versions:
            raise ValueError(f"Duplicate distribution: {name}")
        versions[name] = meta["Version"]
    if set(versions) != EXPECTED:
        raise ValueError(f"Unexpected native distributions: {versions}")
    for name in EXPECTED - {"gameunfold"}:
        if versions[name] != VERSION:
            raise ValueError(f"Unexpected Qt wheel version: {versions}")
    qt = site / "PySide6"
    if any(qt.glob("QtWebEngine*.so")) or any(qt.glob("QtPdf*.so")):
        raise ValueError("Unexpected WebEngine/PDF binding")
    # Essentials can ship an image plugin whose separate PDF library is absent.
    # Keep the wheel's notices and metadata; record this narrowly scoped omission.
    orphan = qt / "Qt/plugins/imageformats/libqpdf.so"
    if orphan.exists():
        if any((qt / "Qt/lib").glob("libQt6Pdf.so*")):
            raise ValueError("Unexpected bundled PDF library")
        orphan.unlink()
        print("Omitted orphan PDF image plugin: PySide6/Qt/plugins/imageformats/libqpdf.so")
    print("PASS: native staged Python distributions:", versions)
    print("Qt payload regular file bytes:", sum(
        path.stat().st_size for path in qt.rglob("*") if path.is_file() and not path.is_symlink()
    ))


if __name__ == "__main__":
    mode, target = sys.argv[1:]
    if mode == "prepare":
        prepare(Path(target).resolve(strict=True))
    elif mode == "verify":
        verify(Path(target).resolve(strict=True))
    else:
        raise SystemExit("Expected prepare or verify")
