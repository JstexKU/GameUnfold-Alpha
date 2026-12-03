"""Experimental pruning in a disposable Qt venv only; never edit a wheel or host."""
import hashlib
import json
import re
import runpy
import subprocess
import sys
from pathlib import Path

# Do not prune Qt Quick/QML generally, client Wayland plugins, or notices.
SERVER_ONLY = frozenset({
    "Qt/lib/libQt6WaylandEglCompositorHwIntegration.so.6",
    "Qt/plugins/wayland-graphics-integration-server/libqt-wayland-compositor-dmabuf-server-buffer.so",
    "Qt/plugins/wayland-graphics-integration-server/libqt-wayland-compositor-drm-egl-server-buffer.so",
    "Qt/plugins/wayland-graphics-integration-server/libqt-wayland-compositor-linux-dmabuf-unstable-v1.so",
    "Qt/plugins/wayland-graphics-integration-server/libqt-wayland-compositor-linux-dmabuf-v1.so",
    "Qt/plugins/wayland-graphics-integration-server/libqt-wayland-compositor-shm-emulation-server.so",
    "Qt/plugins/wayland-graphics-integration-server/libqt-wayland-compositor-vulkan-server.so",
    "Qt/plugins/wayland-graphics-integration-server/libqt-wayland-compositor-wayland-egl.so",
    "Qt/plugins/wayland-graphics-integration-server/libqt-wayland-compositor-wayland-eglstream-controller.so",
})

GROUPS = {
    "vectorimage_lottie": (
        "Qt/lib/libQt6QuickVectorImage", "Qt/lib/libQt6Lottie",
        "Qt/qml/QtQuick/VectorImage/", "Qt/plugins/vectorimageformats/",
        "Qt/metatypes/qt6quickvectorimage", "Qt/metatypes/qt6lottie",
        "svgtoqml",
    ),
    "timeline": (
        "Qt/lib/libQt6QuickTimeline", "Qt/qml/QtQuick/Timeline/",
        "Qt/metatypes/qt6quicktimeline",
    ),
    "compositor": ("Qt/lib/libQt6WaylandCompositor", "Qt/qml/QtWayland/Compositor/"),
    "virtual_keyboard": (
        "Qt/qml/QtQuick/VirtualKeyboard/",
        "Qt/plugins/platforminputcontexts/libqtvirtualkeyboardplugin.so",
    ),
    "qml_compiler": (
        "Qt/lib/libQt6QmlCompiler", "Qt/libexec/qmlcachegen",
        "Qt/libexec/qmlimportscanner", "qmlformat", "qmllint", "qmlls",
    ),
}


def candidates(relative):
    if not relative.startswith("PySide6/"):
        return None
    name = relative.removeprefix("PySide6/")
    if re.search(r"(?i)(?:^|/)(?:licenses?|copying|notice|copyright)", name):
        return None
    if name in SERVER_ONLY:
        return "compositor"
    for group, prefixes in GROUPS.items():
        if any(name.startswith(prefix) for prefix in prefixes):
            return group
    return None


def graph(site):
    files, native, groups = {}, {}, {group: set() for group in GROUPS}
    for directory in ("PySide6", "shiboken6"):
        for path in sorted((site / directory).rglob("*")):
            if not path.is_file() and not path.is_symlink():
                continue
            if not path.resolve(strict=True).is_relative_to(site):
                raise ValueError(f"Unexpected path outside private site: {path}")
            relative = path.relative_to(site).as_posix()
            files[relative] = path
            group = candidates(relative)
            if group:
                groups[group].add(relative)
            with path.open("rb") as handle:
                if handle.read(4) != b"\x7fELF":
                    continue
            result = subprocess.run(["readelf", "-d", str(path)], check=True,
                                    capture_output=True, text=True, timeout=15)
            needed = re.findall(r"\(NEEDED\).*?\[(.*?)\]", result.stdout)
            soname = re.findall(r"\(SONAME\).*?\[(.*?)\]", result.stdout)
            native[relative] = {"provides": sorted({path.name, *soname}),
                                "needed": sorted(set(needed))}
    if not native or any(not paths for paths in groups.values()):
        raise ValueError("Unexpected wheel layout; review explicit candidate groups")
    return files, native, groups


def trial(output):
    site = Path(sys.prefix).resolve() / "lib/python3.14/site-packages"
    # Require the workflow's exact disposable environment, not a user's venv.
    if not site.is_dir() or not site.resolve().is_relative_to(output.parent / "venv"):
        raise ValueError("Expected private CI trial venv")
    files, native, groups = graph(site)
    accepted = set(groups)
    blocked = {}
    while accepted:
        removed = set().union(*(groups[g] for g in accepted))
        providers = {}
        for path, info in native.items():
            for name in info["provides"]:
                providers.setdefault(name, set()).add(path)
        newly_blocked = {}
        for path, info in native.items():
            if path in removed:
                continue
            for need in info["needed"]:
                owners = providers.get(need, set())
                if not owners or not owners <= removed:
                    continue
                for group in accepted:
                    if owners & groups[group]:
                        newly_blocked.setdefault(group, []).append([path, need])
        if not newly_blocked:
            break
        for group, reasons in newly_blocked.items():
            blocked[group] = sorted(reasons)
            accepted.remove(group)
    removed = set().union(*(groups[g] for g in accepted)) if accepted else set()
    # Preserve all client platform plugins and input contexts except the explicit
    # Qt virtual keyboard plugin, which is independent of GameUnfold's keyboard.
    protected = {
        path for path in files if path.startswith("PySide6/Qt/plugins/platforms/")
        or "libQt6WaylandClient" in path
        or ("Qt/plugins/wayland" in path
            and path.removeprefix("PySide6/") not in SERVER_ONLY)
    }
    if any("Qt/plugins/wayland" in path and
           path.removeprefix("PySide6/") not in SERVER_ONLY for path in removed):
        raise ValueError("Unexpected Wayland plugin removal")
    if removed & protected:
        raise ValueError("Trial would remove protected Wayland client paths")
    if not any("wayland" in path.lower() for path in protected):
        raise ValueError("Expected bundled Wayland client support")
    entries = []
    for name in sorted(removed):
        path = files[name]
        with path.open("rb") as handle:
            digest = hashlib.file_digest(handle, "sha256").hexdigest()
        entries.append({"path": name, "bytes": path.lstat().st_size, "sha256": digest})
    report = {
        "native_graph": native,
        "candidate_groups": {group: sorted(paths) for group, paths in groups.items()},
        "accepted_groups": sorted(accepted), "blocked_groups": blocked,
        "protected_client_paths": sorted(protected), "removed": entries,
        "removed_bytes": sum(entry["bytes"] for entry in entries),
        "limits": [
            "ELF DT_NEEDED only; not a complete dynamic plugin or QML import graph",
            "Disposable venv experiment; no release package or wheel rewritten",
            "Offscreen/XCB smoke only; native Wayland and platform IME need physical tests",
            "No licensing or advisory clearance",
        ],
    }
    (output / "pruning-trial.json").write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps({key: report[key] for key in (
        "accepted_groups", "blocked_groups", "removed_bytes")}, indent=2), flush=True)
    for entry in entries:
        print("REMOVE TRIAL", entry["path"], entry["bytes"], flush=True)
    for name in sorted(removed):
        files[name].unlink()
    if not removed:
        print("BLOCKED: no explicit candidate group passed ELF graph review", flush=True)
        return
    assert all(not files[name].exists() for name in removed)
    assert all(files[name].exists() for name in protected)
    print("PASS: disposable removal, surviving ELF dependency names preserved", flush=True)


def smoke(source, output):
    scope = runpy.run_path(str(source / "packaging/qt-audit/wheel-scope.py"))
    scope["smoke"](source, output)


def keyboard(source):
    sys.path.insert(0, str(source / "src"))
    from PySide6.QtWidgets import QApplication, QDialog, QWidget

    from gameunfold.ui.keyboard import ScreenKeyboard

    app = QApplication([])
    parent = QWidget()
    parent.show()
    for ru, letter in ((False, "q"), (True, "й")):
        dialog = ScreenKeyboard(parent, "", 32, ru)
        dialog.show()
        app.processEvents()
        dialog.character_rows[1][0].click()
        assert dialog.draft.text() == letter
        dialog.space_button.click()
        dialog.shift_button.click()
        dialog.character_rows[1][0].click()
        assert dialog.draft.text() == f"{letter} {letter.upper()}"
        dialog.backspace_button.click()
        assert dialog.draft.text() == f"{letter} "
        dialog.enter_button.click()
        assert dialog.result() == QDialog.DialogCode.Accepted
        dialog.close()
    parent.close()
    print("PASS: GameUnfold local English/Russian keyboard, shift, space, backspace, apply")


if __name__ == "__main__":
    mode = sys.argv[1]
    if mode == "trial":
        trial(Path(sys.argv[2]).resolve(strict=True))
    elif mode == "smoke":
        smoke(Path(sys.argv[2]).resolve(strict=True), Path(sys.argv[3]))
    elif mode == "keyboard":
        keyboard(Path(sys.argv[2]).resolve(strict=True))
    else:
        raise SystemExit("Unknown experiment mode")
