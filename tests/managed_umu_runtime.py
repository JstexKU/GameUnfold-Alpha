"""Run independent Windows fixtures through selected native system UMU."""
import hashlib
import os
import sys
import time
from pathlib import Path

from gameunfold.downloads.analysis import scan
from gameunfold.library.installed import adopt, read_installation
from gameunfold.library.local import Library
from gameunfold.runners import umu
from gameunfold.runners.dependencies import prepare_dependencies, recorded_verbs
from gameunfold.runners.install import install, make_request
from gameunfold.runners.launch import build_launch, execute
from gameunfold.runners.prefix import Prefix
from gameunfold.storage.paths import Paths


def supervised(plan, root, name, timeout, prepare=None):
    log = root / f"{name}.log"
    deadline = time.monotonic() + timeout
    started = []
    try:
        code = execute(
            plan, root / "managed-lock", log,
            lambda: time.monotonic() >= deadline, started.append, prepare=prepare,
        )
    finally:
        if log.is_file():
            print(log.read_text(errors="replace"), flush=True)
    assert code == 0 and started, (name, code, started)
    assert time.monotonic() < deadline, name


def font_digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest() if path.is_file() else None


def installer_and_dependencies(root, runner, game, executable):
    source = root.parent / "installer"
    storage = root / "installed-games"
    storage.mkdir(mode=0o700)
    state = root / "installations"
    plan, = scan(source).plans
    assert plan.action == "proton_exe" and plan.evidence.technology == "NSIS"
    assert plan.evidence.confidence == "signature"
    request = make_request(source, plan, runner, storage)
    source_hash = hashlib.sha256((source / "setup.exe").read_bytes()).hexdigest()
    started = []
    deadline = time.monotonic() + 300
    result = install(
        request, state, root / "managed-lock", (), "system",
        lambda: time.monotonic() >= deadline, started.append,
    )
    if result.log.is_file():
        print(result.log.read_text(errors="replace"), flush=True)
    assert result.status == "exit_zero" and result.exit_code == 0 and started, result
    assert read_installation(state, result.key).prefix == result.prefix
    assert hashlib.sha256((source / "setup.exe").read_bytes()).hexdigest() == source_hash
    candidates = [p / "GameUnfoldFixture" for p in result.roots if p.name == "Games"]
    installed = next(p for p in candidates if (p / "installed.txt").is_file())
    assert (installed / "installed.txt").read_text(encoding="ascii") == "GU_INSTALL_OK"
    demo = installed / "Demo.exe"
    assert demo.read_bytes() == game.read_bytes()
    print("PASS: real NSIS installation with verified payload and receipt", flush=True)

    manager = Prefix(storage, result.key)
    assert manager.path == result.prefix and manager.last_runner() == str(runner)
    fonts = installed.parent.parent / "windows" / "Fonts"
    if not fonts.is_dir():
        fonts = installed.parent.parent / "windows" / "fonts"
    assert fonts.is_dir(), fonts
    # Require a material change to at least one font, not just a history entry.
    names = ("arial.ttf", "times.ttf")
    before = {name: font_digest(fonts / name) for name in names}
    shared = {}
    for name in names:
        path = fonts / name
        if path.is_symlink():
            target = path.resolve(strict=True)
            shared[target] = font_digest(target)
            print(f"Initial font link: {path.name} -> {path.readlink()}", flush=True)
    history, limited = recorded_verbs(manager.path)
    alias = manager.path / "pfx"
    print(f"Prefix pfx alias: {alias.readlink() if alias.is_symlink() else 'directory'}; "
          f"Winetricks history: {sorted(history)}, limited={limited}", flush=True)
    assert not limited and "corefonts" not in history, (history, limited)
    snapshots = []
    dependency = build_launch(
        demo, runner, storage, (), "system",
        persistent_prefix=manager.path, winetricks=("corefonts",),
    )
    assert dependency.command == (str(executable), "winetricks", "corefonts")
    def prepare():
        snapshot = prepare_dependencies(manager, runner, ("corefonts",))
        snapshots.append(snapshot)
        for name in names:
            path = fonts / name
            assert not path.is_symlink(), path
            assert font_digest(snapshot / "prefix" / path.relative_to(manager.path)) == before[name]

    supervised(dependency, root, "dependency", 600, prepare=prepare)
    assert len(snapshots) == 1 and snapshots[0] in manager.snapshots()
    snapshot = snapshots[0] / "prefix"
    for name in names:
        path = fonts / name
        assert path.is_file() and path.stat().st_size > 1024, path
        with path.open("rb") as handle:
            assert handle.read(4) == bytes.fromhex("00010000"), path
        assert font_digest(snapshot / path.relative_to(manager.path)) == before[name]
    assert any(font_digest(fonts / name) != before[name] for name in names)
    for target, digest in shared.items():
        assert font_digest(target) == digest, f"Shared Proton font changed: {target}"
    history, limited = recorded_verbs(manager.path)
    assert not limited and "corefonts" in history, (history, limited)
    print("PASS: real Winetricks corefonts and pre-change prefix snapshot", flush=True)

    marker = installed / "launch-result.txt"
    assert not marker.exists()
    launch = build_launch(demo, runner, storage, (), "system", persistent_prefix=manager.path)
    assert launch.command == (str(executable), str(demo))
    supervised(launch, root, "installed-launch", 240)
    assert marker.read_text(encoding="ascii") == "GU_GAMEUNFOLD_LAUNCH_OK"
    print("PASS: installed Windows PE still runs after dependency installation", flush=True)


def msi_installation(root, runner, game, executable):
    source = root.parent / "msi"
    package = source / "fixture.msi"
    storage = root / "msi-games"
    storage.mkdir(mode=0o700)
    state = root / "msi-installations"
    lock = root / "managed-lock"
    plan, = scan(source).plans
    assert plan.path == package.name and plan.action == "msiexec"
    assert plan.evidence.technology == "MSI" and plan.evidence.confidence == "signature"
    request = make_request(source, plan, runner, storage)
    source_hash = font_digest(package)
    assert source_hash is not None
    started = []
    deadline = time.monotonic() + 300
    result = install(
        request, state, lock, (), "system",
        lambda: time.monotonic() >= deadline, started.append,
    )
    if result.log.is_file():
        print(result.log.read_text(errors="replace"), flush=True)
    assert result.status == "exit_zero" and result.exit_code == 0 and started, result
    assert read_installation(state, result.key).prefix == result.prefix
    assert font_digest(package) == source_hash
    installed = [
        folder / "GameUnfoldMsiFixture" for folder in result.roots
        if (folder / "GameUnfoldMsiFixture/Demo.exe").is_file()
    ]
    assert len(installed) == 1, result.roots
    demo = installed[0] / "Demo.exe"
    assert demo.read_bytes() == game.read_bytes()
    assert (installed[0] / "installed.txt").read_bytes() == b"GU_MSI_PAYLOAD_OK"
    print("PASS: real MSI installation via msiexec with verified payload and receipt", flush=True)

    report = next(report for folder in result.roots if (report := scan(folder)).candidates)
    discovered = [Path(report.root) / item.path for item in report.candidates]
    assert demo in discovered, discovered
    print("PASS: installation scan prioritizes the folder containing the installed PE", flush=True)

    database = root / "msi-library.sqlite3"
    game_id = adopt(Library(database), state, result.key, discovered[discovered.index(demo)], "MSI fixture", lock)
    imported, = Library(database).list()
    assert imported.id == game_id and imported.prefix_key == result.key
    assert imported.executable == str(demo) and imported.runner == str(runner)
    assert imported.prefix_root == str(storage)
    manager = Prefix(Path(imported.prefix_root), imported.prefix_key)
    assert manager.path == result.prefix and manager.last_runner() == str(runner)
    marker = demo.parent / "launch-result.txt"
    assert not marker.exists()
    launch = build_launch(
        Path(imported.executable), Path(imported.runner), storage, (), "system",
        persistent_prefix=manager.path,
    )
    assert launch.command == (str(executable), str(demo))
    supervised(launch, root, "msi-installed-launch", 240)
    assert marker.read_text(encoding="ascii") == "GU_GAMEUNFOLD_LAUNCH_OK"
    print("PASS: imported MSI application executes with original prefix and system UMU", flush=True)


def main():
    root = Path(sys.argv[1]).resolve(strict=True)
    runner = Path(sys.argv[2]).resolve(strict=True)
    game = Path(sys.argv[3]).resolve(strict=True)
    assert root.is_dir() and not any(root.iterdir())
    assert runner.is_relative_to(root.parent) and game.is_relative_to(root.parent)
    assert os.environ.get("DISPLAY") and os.environ.get("XAUTHORITY")
    for key in (
        "HOME", "XDG_CONFIG_HOME", "XDG_DATA_HOME", "XDG_CACHE_HOME",
        "XDG_STATE_HOME", "XDG_RUNTIME_DIR",
    ):
        folder = root / key.lower()
        folder.mkdir(mode=0o700)
        os.environ[key] = str(folder)
    # No dependency on a runner's personal D-Bus or Wine/Steam state.
    os.environ.pop("DBUS_SESSION_BUS_ADDRESS", None)
    assert not umu.is_flatpak()
    paths = Paths.discover()
    paths.prepare()
    assert umu.MANAGED_UMU_PAUSED and umu.selected_version() == "system"
    executable = umu.resolve_umu()
    assert executable == "/usr/bin/umu-run"
    prefix = root / "prefix"
    marker = game.parent / "launch-result.txt"
    assert not marker.exists() and not prefix.exists()
    plan = build_launch(
        game, runner, paths.data / "prefixes", (), "system",
        persistent_prefix=prefix,
    )
    assert plan.command == (str(executable), str(game))
    assert plan.environment["PROTONPATH"] == str(runner)
    assert plan.environment["WINEPREFIX"] == str(prefix)
    assert plan.environment["HOME"] == str(root / "home")
    assert plan.environment["XDG_DATA_HOME"] == str(root / "xdg_data_home")
    assert "UMU_FOLDERS_PATH" not in plan.environment
    log = root / "launch.log"
    deadline = time.monotonic() + 1500
    started = []
    try:
        code = execute(
            plan, root / "managed-lock", log,
            lambda: time.monotonic() >= deadline, started.append,
        )
    finally:
        if log.is_file():
            print(log.read_text(errors="replace"), flush=True)
    assert code == 0 and started, (code, started)
    assert marker.is_file(), "Windows child did not write the launch marker"
    assert marker.read_text(encoding="ascii") == "GU_GAMEUNFOLD_LAUNCH_OK"
    assert (prefix / "drive_c").is_dir() or (prefix / "pfx" / "drive_c").is_dir()
    assert (root / "xdg_data_home" / "umu").is_dir()
    print("PASS: real Windows PE through selected system UMU and GE-Proton", flush=True)
    if sys.argv[4:] == ["--launch-only"]:
        return
    assert sys.argv[4:] in ([], ["--launch-and-msi"]), sys.argv[4:]
    if not sys.argv[4:]:
        installer_and_dependencies(root, runner, game, executable)
    msi_game = root.parent / "msi-build/Demo.exe"
    assert msi_game.is_file()
    msi_installation(root, runner, msi_game, executable)


if __name__ == "__main__":
    main()
