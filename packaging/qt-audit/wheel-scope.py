"""Inventory verified CI wheels and probe an isolated Essentials-only environment."""
import argparse
import ast
import email
import hashlib
import importlib
import importlib.metadata
import json
import re
import sys
import zipfile
from pathlib import Path

EXPECTED = {
    "pyside6": "6.12.0",
    "pyside6-essentials": "6.12.0",
    "pyside6-addons": "6.12.0",
    "pyside6-pdf": "6.12.0.140",
    "pyside6-webengine": "6.12.0.140",
    "shiboken6": "6.12.0",
}
BASIC = {"pyside6-essentials", "shiboken6"}
REVIEW = (
    "Charts", "Coap", "DataVisualization", "Graphs", "Grpc", "HttpServer",
    "Lottie", "Mqtt", "NetworkAuth", "QmlCompiler", "Quick3D",
    "QuickTimeline", "VirtualKeyboard", "WaylandCompositor", "QuickVectorImage",
)
ALLOWED = {"QtCore", "QtGui", "QtWidgets", "QtSvg", "QtNetwork"}


def canonical(name):
    return re.sub(r"[-_.]+", "-", name).lower()


def modules(source):
    result = {}
    for path in sorted((source / "src/gameunfold").rglob("*.py")):
        for node in ast.walk(ast.parse(path.read_text(), filename=str(path))):
            names = []
            if isinstance(node, ast.Import):
                names = [alias.name for alias in node.names]
            elif isinstance(node, ast.ImportFrom):
                if node.module == "PySide6":
                    names = ["PySide6." + alias.name for alias in node.names]
                else:
                    names = [node.module or ""]
            for name in names:
                if name.startswith("PySide6."):
                    module = name.split(".")[1]
                    result.setdefault(module, set()).add(path.relative_to(source).as_posix())
    return {k: sorted(v) for k, v in sorted(result.items())}


def inventory(source, wheelhouse, output, revision):
    imports = modules(source)
    if not imports or set(imports) - ALLOWED:
        raise ValueError(f"Review Qt source imports: {sorted(imports)}")
    rows = {}
    providers = {}
    for path in sorted(wheelhouse.glob("*.whl")):
        name = canonical(path.name.split("-")[0])
        if name not in EXPECTED:
            continue
        if name in rows:
            raise ValueError(f"Duplicate wheel {name}")
        with zipfile.ZipFile(path) as wheel:
            members = [entry for entry in wheel.infolist() if not entry.is_dir()]
            metadata, = [entry for entry in members if entry.filename.endswith(".dist-info/METADATA")]
            meta = email.message_from_bytes(wheel.read(metadata))
            if canonical(meta["Name"]) != name or meta["Version"] != EXPECTED[name]:
                raise ValueError(f"Unexpected wheel identity {path.name}")
            native = [entry.filename for entry in members
                      if re.search(r"\.so(?:\.[0-9]+)*$", entry.filename)]
            for entry in native:
                match = re.fullmatch(r"PySide6/(Qt[A-Za-z0-9]+)\.abi3\.so", entry)
                if match:
                    providers.setdefault(match[1], []).append(name)
            with path.open("rb") as handle:
                digest = hashlib.file_digest(handle, "sha256").hexdigest()
            rows[name] = {
                "filename": path.name, "version": meta["Version"], "sha256": digest,
                "wheel_bytes": path.stat().st_size,
                "uncompressed_member_bytes": sum(entry.file_size for entry in members),
                "members": len(members), "native_paths": native,
                "requires_dist": meta.get_all("Requires-Dist", []),
                "declared_license_expression": meta["License-Expression"] or "UNKNOWN",
                "notice_candidates": [
                    entry.filename for entry in members
                    if re.search(r"(?i)(?:^|/)(?:licenses?/|license[^/]*$|copying[^/]*$|notice[^/]*$|copyright[^/]*$)",
                                 entry.filename)
                ],
                "module_review_candidates": [
                    entry for entry in native if any(
                        "Qt6" + module in entry or "/Qt" + module in entry for module in REVIEW
                    )
                ],
            }
    if set(rows) != set(EXPECTED):
        raise ValueError(f"Missing exact wheels: {set(EXPECTED) - set(rows)}")
    mapping = {module: providers.get(module, []) for module in imports}
    if any(len(owners) != 1 for owners in mapping.values()):
        raise ValueError(f"Ambiguous or absent Qt import providers: {mapping}")
    groups = {
        "full_metapackage_set": set(EXPECTED),
        "essentials_addons_set": BASIC | {"pyside6-addons"},
        "essentials_only_set": BASIC,
    }
    totals = {
        label: {key: sum(rows[name][key] for name in names)
                for key in ("wheel_bytes", "uncompressed_member_bytes", "members")}
        for label, names in groups.items()
    }
    report = {
        "source_revision": revision, "source_imports": imports, "providers": mapping,
        "wheels": rows, "comparison": totals,
        "limits": [
            "CI cached x86_64 wheel inventory, not extracted DEB/RPM/AppImage/Flatpak",
            "ZIP member sums are not final installed or compressed package sizes",
            "static imports do not prove dynamic plugin or transitive dependencies",
            "module names flag legal/advisory review, not license or security clearance",
        ],
    }
    (output / "qt-wheel-inventory.json").write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps({"providers": mapping, "comparison": totals}, indent=2), flush=True)
    for name, row in rows.items():
        print(name, row["version"], row["wheel_bytes"], row["uncompressed_member_bytes"],
              "review candidates:", len(row["module_review_candidates"]), flush=True)
    if any(owners[0] not in BASIC for owners in mapping.values()):
        raise ValueError("Essentials-only candidate lacks an imported binding")


def smoke(source, output):
    import PySide6
    from PySide6.QtCore import QSettings, qVersion
    from PySide6.QtGui import QImage
    from PySide6.QtNetwork import QSslSocket
    from PySide6.QtSvg import QSvgRenderer
    from PySide6.QtWidgets import QApplication

    site = Path(sys.prefix).resolve()
    actual = {
        canonical(dist.metadata["Name"]): dist.version
        for dist in importlib.metadata.distributions()
    }
    assert {name for name in actual if name.startswith("pyside6") or name == "shiboken6"} == BASIC
    assert all(actual[name] == EXPECTED[name] for name in BASIC)
    assert qVersion() == EXPECTED["pyside6-essentials"]
    assert Path(PySide6.__file__).resolve().is_relative_to(site)
    for name in modules(source):
        module = importlib.import_module("PySide6." + name)
        assert Path(module.__file__).resolve().is_relative_to(site)
    sys.path.insert(0, str(source / "src"))
    from gameunfold.ui.app import Window, application_icon

    app = QApplication([])
    assert app.platformName() in ("offscreen", "xcb", "wayland")
    import os
    if os.environ.get("QT_QPA_PLATFORM") == "wayland":
        assert app.platformName() == "wayland"
    assert not application_icon().isNull()
    svg = QSvgRenderer(str(source / "src/gameunfold/assets/gameunfold.svg"))
    assert svg.isValid()
    png = output / "fixture.png"
    image = QImage(16, 16, QImage.Format.Format_RGB32)
    image.fill(0xff123456)
    assert image.save(str(png), "PNG")
    assert not QImage(str(png)).isNull()
    assert QSslSocket.supportsSsl()
    window = Window(QSettings(str(output / "settings.ini"), QSettings.Format.IniFormat),
                    output / "library.sqlite3")
    try:
        window.show()
        for page in ("home", "library", "settings"):
            window.show_page(page)
            app.processEvents()
        assert window.isVisible()
        maps = Path("/proc/self/maps").read_text().splitlines()
        qt = sorted({line.split()[-1] for line in maps if "/libQt6" in line and ".so" in line})
        assert qt and all(Path(path).resolve().is_relative_to(site) for path in qt), qt
        print(json.dumps({"qt": qVersion(), "platform": app.platformName(),
                          "loaded_qt": [Path(path).name for path in qt]}, indent=2), flush=True)
        print("PASS: Essentials-only application GUI, SVG, PNG and Qt SSL capability", flush=True)
    finally:
        window.close()
        app.processEvents()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("inventory", "smoke"))
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--wheelhouse", type=Path)
    parser.add_argument("--revision")
    args = parser.parse_args()
    if args.mode == "inventory":
        inventory(args.source, args.wheelhouse, args.output, args.revision)
    else:
        smoke(args.source, args.output)


if __name__ == "__main__":
    main()
