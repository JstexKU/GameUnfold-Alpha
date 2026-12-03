"""Render the real Qt interface using isolated demo fixtures, never launch games."""
import base64
import html
import os
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace

from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QApplication

from gameunfold.hardware.diagnostics import CommandResult, Diagnostics, NvidiaDevice
from gameunfold.hardware.probe import GPU, Hardware
from gameunfold.hardware.readiness import FeatureCheck
from gameunfold.library.steam import SteamScan, scan_steam
from gameunfold.runners.proton import Proton
from gameunfold.storage.inventory import Filesystem, Inventory, Target, Usage
from gameunfold.storage.report import StorageReport
from gameunfold.ui.app import PAGE_IDS, PAGES, Window
from gameunfold.ui.keyboard import ScreenKeyboard


def main(output):
    output.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="gu-preview-") as directory:
        root = Path(directory)
        os.environ["HOME"] = str(root)
        for kind in ("DATA", "CONFIG", "CACHE", "STATE"):
            path = root / kind.lower()
            path.mkdir()
            os.environ[f"XDG_{kind}_HOME"] = str(path)
        app = QApplication([])
        settings = QSettings(str(root / "settings.ini"), QSettings.Format.IniFormat)
        window = Window(settings, root / "library.sqlite3", handheld=True)
        window.page_changed = lambda _index: None
        window.language.setCurrentIndex(window.language.findData("ru"))
        window.theme.setCurrentIndex(window.theme.findData("graphite"))
        runner = Proton("GE-Proton (demo)", root / "proton" / "GE-Proton", "managed")
        (runner.path / "files/bin").mkdir(parents=True)
        (runner.path / "proton").touch(mode=0o700)
        (runner.path / "files/bin/wine").touch()
        window.proton.installed = [runner, Proton("Proton-CachyOS (demo)", root / "proton" / "CachyOS", "system")]
        settings.setValue("proton/default", str(runner.path))
        window.proton.populate()
        library = window.library.library
        for i, name in enumerate(("Cyberpunk 2077", "The Witcher 3", "Baldur's Gate 3", "Control")):
            exe = root / f"game-{i}" / "game.exe"
            exe.parent.mkdir()
            exe.write_bytes(b"MZ")
            library.save(name, exe, str(runner.path))
        games = library.list()
        for i, game in enumerate(games):
            library.set_favorite(game.prefix_key, i < 2)
            library.record_session(game.prefix_key, (i + 1) * 3600, 1795766400 + i, root / "demo.log")
        window.library.refresh()
        window.home.refresh()
        window.prefixes.refresh()
        gpu = GPU("0000:07:00.0", "NVIDIA", "demo", "NVIDIA GeForce RTX 5070",
                  "discrete", "nvidia", 12227 * 1024**2, True)
        hardware = Hardware("AMD Ryzen 5 5600", 6, 12, int(31.25 * 1024**3),
                            20 * 1024**3, "CachyOS (demo)", "Linux (demo)", "wayland", "KDE", (gpu,))
        window.hardware.accept(hardware)
        window.graphics.gpus = (gpu,)
        window.graphics.loaded = True
        window.graphics.populate()
        window.diagnostics.accept(Diagnostics(
            CommandResult("ok"), (NvidiaDevice(gpu.pci, gpu.name, "demo", 12227),),
            CommandResult("ok"), "1.4", (), CommandResult("ok", "OpenGL (demo)"),
            ("libvulkan.so.1", "libGL.so.1", "libGLX.so.0", "libEGL.so.1"),
            {"umu-run": "/demo/umu-run", "mangohud": "/demo/mangohud"},
            (FeatureCheck("umu", "found", "/demo/umu-run"),
             FeatureCheck("torrent", "found", "2.x demo"),
             FeatureCheck("archive", "found"),
             FeatureCheck("gamemode", "missing"),
             FeatureCheck("mangohud", "found"),
             FeatureCheck("isolation", "found"),
             FeatureCheck("controller", "error")),
        ))
        gib = 1024**3
        report = StorageReport(Inventory((
            Usage(Target("game_estimate", "Games", root), 200, 160*gib, 160*gib),
            Usage(Target("download", "Downloads", root), 120, 42*gib, 42*gib),
            Usage(Target("proton", "Proton", root), 40, 8*gib, 8*gib),
        ), (Filesystem(1, Path("/demo/games"), 1000*gib, 350*gib, 340*gib),
            Filesystem(2, Path("/demo/system"), 500*gib, 100*gib, 95*gib)), False))
        window.storage.accept(report)
        window.storage.controls()
        rows = []
        for i, (name, state, percent, ready) in enumerate((
            ("Demo download A", "downloading", 64, False),
            ("Demo download B", "paused", 100, False),
            ("Demo download C", "complete", 100, True),
        )):
            rows.append({
                "key": str(i), "name": name, "folder": str(root), "state": state,
                "progress": percent, "cached": i == 1, "done": percent*gib//10,
                "total": 10*gib, "analysis_ready": ready,
                "down": 20*1024**2 if i == 0 else 0, "up": 0,
                "peers": 12 if i == 0 else 0, "seeds": 5 if i == 0 else 0,
                "eta": 190 if i == 0 else None, "error": "",
            })
        window.downloads.analysis_callback = None
        window.downloads.engine = SimpleNamespace(poll=lambda: None, rows=lambda: rows)
        window.downloads.refresh()
        steam = root / "Steam"
        for i, name in enumerate(("Portal 2", "Half-Life 2", "Stardew Valley"), 100):
            apps = steam / "steamapps"
            (apps / "common" / name).mkdir(parents=True)
            (apps / f"appmanifest_{i}.acf").write_text(
                f'"AppState" {{ "appid" "{i}" "name" "{name}" "installdir" "{name}" "StateFlags" "4" }}',
                encoding="utf-8",
            )
        scan = scan_steam((steam,))
        window.steam.accept(SteamScan(scan.games, scan.libraries, (), False))
        window.steam.table.selectRow(0)
        window.launch.operation = "scan"
        window.launch.accept([runner])
        window.launch.exe.setText(games[0].executable)
        window.resize(1280, 800)
        window.show()
        window.set_fullscreen(True)
        app.processEvents()
        gallery = []
        for i, key in enumerate(PAGE_IDS, 1):
            window.show_page(key)
            app.processEvents()
            name = f"{i:02d}-{key}.png"
            target = output / name
            if not window.grab().save(str(target), "PNG"):
                raise RuntimeError(f"Could not save {target}")
            gallery.append((PAGES[i-1][1], target))
            print(f"Rendered {name}", flush=True)
        window.show_page("library")
        window.library.list.setCurrentRow(0)
        window.library.open_game_page()
        app.processEvents()
        target = output / "15-game-detail.png"
        if window.grab().save(str(target), "PNG"):
            gallery.append(("Карточка игры", target))
        window.library.close_game_page()
        window.show_page("library")
        keyboard = ScreenKeyboard(window, "Cyberpunk 2077", 4096, True)
        keyboard.show()
        app.processEvents()
        for name, title in (
            ("16-keyboard-ru.png", "Русская клавиатура"),
            ("17-keyboard-en.png", "English keyboard"),
            ("18-keyboard-symbols.png", "Символы 123"),
            ("19-keyboard-symbols-extra.png", "Символы #+="),
        ):
            app.processEvents()
            target = output / name
            if not keyboard.grab().save(str(target), "PNG"):
                raise RuntimeError(f"Could not save {target}")
            gallery.append((title, target))
            print(f"Rendered {name}", flush=True)
            if name.startswith("16"):
                keyboard.switch_language()
            elif name.startswith("17"):
                keyboard.switch_symbols()
            elif name.startswith("18"):
                keyboard.toggle_shift()
        keyboard.reject()
        window.set_fullscreen(False)
        window.resize(1000, 600)
        app.processEvents()
        for key in ("home", "library", "settings"):
            window.show_page(key)
            app.processEvents()
            target = output / f"compact-{key}.png"
            if not window.grab().save(str(target), "PNG"):
                raise RuntimeError(f"Could not save {target}")
            gallery.append((f"1000×600 — {key}", target))
        window.show_page("library")
        for mode in ("compact", "full"):
            window.navigation_layout.setCurrentIndex(window.navigation_layout.findData(mode))
            app.processEvents()
            target = output / f"sidebar-{mode}.png"
            if not window.sidebar.grab().save(str(target), "PNG"):
                raise RuntimeError(f"Could not save {target}")
            gallery.append((f"Sidebar — {mode}", target))
        window.downloads.engine = None
        window.close()
        app.processEvents()
        parts = ['<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>GameUnfold Handheld</title><style>body{margin:16px;background:#202124;color:#e8e9ec;font:16px sans-serif}img{max-width:100%;height:auto;border:1px solid #555}section{margin:24px auto;max-width:1280px}</style><h1>GameUnfold — Handheld</h1><p>Реальные Qt-рендеры портативного режима, тема Graphite, виртуальный X11. Демонстрационные данные, не снимки Steam Deck или личного компьютера.</p>']
        for title, image in gallery:
            data = base64.b64encode(image.read_bytes()).decode("ascii")
            parts.append(f'<section><h2>{html.escape(title)}</h2><img src="data:image/png;base64,{data}"></section>')
        (output / "gallery.html").write_text("\n".join(parts), encoding="utf-8")

if __name__ == "__main__":
    main(Path(sys.argv[1]))
