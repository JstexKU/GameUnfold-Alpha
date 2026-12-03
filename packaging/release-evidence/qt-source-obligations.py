"""Map verified Qt source candidates to retained native paths; never infer a grant."""
import json
import re
import sys
from pathlib import Path


def main():
    root, output = map(Path, sys.argv[1:])
    qt = json.loads((root / "qt/qt-attribution-register.json").read_text())
    native = json.loads((root / "native/native-register.json").read_text())
    assert len(qt["archives"]) == 10 and len(qt["notice_digest_index"]) == 223
    assert len(qt["attributions"]) == 120 and len(qt["parse_findings"]) == 7
    sources = {}
    for module, archive in qt["archives"].items():
        name = f"{module}-everywhere-src-6.12.0.tar.xz"
        if module == "pyside-setup":
            url = "https://download.qt.io/official_releases/QtForPython/pyside6/PySide6-6.12.0-src/" + name
        else:
            url = "https://download.qt.io/archive/qt/6.12/6.12.0/submodules/" + name
        sources[module] = {"url": url, "sha256": archive["archive_sha256"],
                           "corresponding_build_source": "UNVERIFIED",
                           "source_delivery": "OPEN"}
    patterns = [
        ("pyside-setup", r"(?i)(?:libpyside6|libshiboken6|shiboken6/|PySide6/Qt[^/]*[.]so)"),
        ("qtbase", r"libQt6(?:Core|Gui|Widgets|Network|DBus|OpenGL|PrintSupport|Sql|Test|Xml|Concurrent|PlatformSupport|XcbQpa)[.]"),
        ("qtdeclarative", r"libQt6(?:Qml|Quick)[^/]*[.]so"),
        ("qtsvg", r"libQt6Svg"),
        ("qtwayland", r"libQt6Wayland"),
        ("qtshadertools", r"libQt6ShaderTools"),
        ("qt5compat", r"libQt6Core5Compat"),
        ("qttools", r"libQt6(?:Help|Designer|UiTools)"),
    ]
    rows = []
    for target, data in native["formats"].items():
        for path, info in data["elf"].items():
            if not re.search(r"(?i)(PySide6|shiboken6|libQt6)", path):
                continue
            matches = [module for module, pattern in patterns if re.search(pattern, path)]
            rows.append({"format": target, "path": path, "sha256": info["sha256"],
                         "source_family_candidates": matches,
                         "status": "OPEN_UNMAPPED" if not matches else "OPEN_CANDIDATE_ONLY"})
    assert rows
    result = {"sources": sources, "binary_source_candidates": rows,
              "parse_findings": qt["parse_findings"],
              "release_status": "NO-GO",
              "required_review": ["Verify exact Qt/PySide build configuration, patches and corresponding source",
                                  "Map remaining plugins, tools and static third-party components",
                                  "Determine applicable license per component and distribution route",
                                  "Prepare accessible corresponding source and applicable LGPL replacement/relink materials",
                                  "Retain required notices and validate actual final packages"],
              "limits": ["Filename matching only; no verified corresponding source relationship",
                         "Upstream download URLs alone are not a completed source delivery obligation",
                         "No commercial license assumed; owner decision remains open"]}
    output.mkdir(parents=True, exist_ok=True)
    (output / "qt-source-obligations.json").write_text(json.dumps(result, indent=2, sort_keys=True) + "\n")
    print("PASS: 10 source archive candidates and", len(rows), "Qt-related ELF occurrences")
    print("Unmapped Qt-related ELF occurrences:", sum(not x["source_family_candidates"] for x in rows))
    print("OPEN: corresponding source and distribution obligations")


if __name__ == "__main__":
    main()
