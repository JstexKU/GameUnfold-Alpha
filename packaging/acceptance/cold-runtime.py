"""Interrupt a real first Steam Runtime download, then let upstream retry."""
import hashlib
import os
import sys
import time
from dataclasses import replace
from pathlib import Path

from gameunfold.runners import runtime, umu
from gameunfold.runners.launch import build_launch, execute
from gameunfold.runners.releases import managed_lock
from gameunfold.storage.paths import Paths

RELEASE = umu.UmuRelease(
    "1.4.4", 430080, "eb590691841f7fad3fc3ad8fd5db4ccb87849fe7948e62b28ece7a4ee48cc851",
)


def partial_archives(root):
    # UMU 1.4.4 get_tempdir chooses TMPDIR or a private directory under UMU_CACHE.
    # Inspect only the disposable locations for the actual upstream archive suffix.
    result = {}
    for base in (root / "tmp", root / "xdg_cache_home/umu"):
        for pattern in ("SteamLinuxRuntime_*.parts", "*/SteamLinuxRuntime_*.parts",
                        ".*/SteamLinuxRuntime_*.parts"):
            for path in base.glob(pattern):
                if path.is_symlink() or not path.is_file():
                    continue
                assert path.resolve().is_relative_to(root)
                try:
                    size = path.stat().st_size
                except FileNotFoundError:
                    continue
                if size >= 65536:
                    result[str(path.relative_to(root))] = size
    return result


def installed_markers():
    return tuple(runtime.runtime_root().glob("*/.installed.ok"))


def main():
    directory, proton, executable = sys.argv[1:]
    root, runner, game = (
        Path(p).resolve(strict=True) for p in (directory, proton, executable)
    )
    assert root.is_dir() and not any(root.iterdir())
    assert runner.is_relative_to(root.parent) and game.is_relative_to(root.parent)
    assert os.environ.get("DISPLAY") and os.environ.get("XAUTHORITY")
    for key in ("HOME", "XDG_CONFIG_HOME", "XDG_DATA_HOME", "XDG_CACHE_HOME",
                "XDG_STATE_HOME", "XDG_RUNTIME_DIR"):
        folder = root / key.lower()
        folder.mkdir(mode=0o700)
        os.environ[key] = str(folder)
    temporary = root / "tmp"
    temporary.mkdir(mode=0o700)
    os.environ.pop("DBUS_SESSION_BUS_ADDRESS", None)
    assert not umu.is_flatpak()
    paths = Paths.discover()
    paths.prepare()
    assert runtime.update_policy() == "auto"
    assert not runtime.runtime_root().exists()
    managed_umu = umu.install(RELEASE, umu.managed_umu_root(), lambda: False, lambda _: None)
    umu.select_version(RELEASE.version)
    initial_hash = hashlib.sha256(managed_umu.read_bytes()).hexdigest()
    proton_hash = hashlib.sha256((runner / "proton").read_bytes()).hexdigest()
    marker = game.parent / "launch-result.txt"
    assert not marker.exists()
    lock = root / "manager-lock"
    prefix = root / "prefix"

    def plan():
        launch = build_launch(
            game, runner, paths.data / "prefixes", (), "system",
            persistent_prefix=prefix, isolate_processes=True,
        )
        assert launch.environment["PROTONPATH"] == str(runner)
        assert launch.environment["WINEPREFIX"] == str(prefix)
        assert not {"UMU_FOLDERS_PATH", "UMU_NO_RUNTIME", "UMU_RUNTIME_UPDATE"} & launch.environment.keys()
        # Test-only placement of upstream temporary files inside the disposable root.
        # Do not add TMPDIR inheritance to production, alter UMU, or bypass TLS.
        return replace(launch, environment={**launch.environment, "TMPDIR": str(temporary)})

    cancelled_on_transfer = {}
    deadline = time.monotonic() + 600

    def stop():
        if not cancelled_on_transfer:
            cancelled_on_transfer.update(partial_archives(root))
        return bool(cancelled_on_transfer) or time.monotonic() >= deadline

    started = []
    quiet = []
    log = root / "interrupted.log"
    try:
        code = execute(plan(), lock, log, stop, started.append, after=quiet.append)
    finally:
        if log.is_file():
            print(log.read_text(errors="replace"), flush=True)
    assert started and cancelled_on_transfer and time.monotonic() < deadline
    output = log.read_text(errors="replace")
    assert "Downloading steamrt" in output, output
    assert "SHA256 is OK" not in output, output
    assert code != 0 and quiet == [False], (code, quiet)
    assert not marker.exists() and not installed_markers()
    print(f"PASS: interrupted real initial archive transfer: {cancelled_on_transfer}", flush=True)
    with managed_lock(lock):
        pass
    # An incomplete upstream download may be retained or discarded by UMU.
    # Do not delete, rename, repair or mark any upstream data as installed.
    before_retry = partial_archives(root)
    time.sleep(1)
    assert partial_archives(root) == before_retry, "Partial download still changing after cancellation"
    assert umu.resolve_umu() == str(managed_umu)
    assert hashlib.sha256(managed_umu.read_bytes()).hexdigest() == initial_hash

    deadline = time.monotonic() + 1500
    started.clear()
    log = root / "recovery.log"
    try:
        code = execute(plan(), lock, log, lambda: time.monotonic() >= deadline, started.append)
    finally:
        if log.is_file():
            print(log.read_text(errors="replace"), flush=True)
    assert code == 0 and started and time.monotonic() < deadline
    assert marker.read_text(encoding="ascii") == "GU_GAMEUNFOLD_LAUNCH_OK"
    installed, = installed_markers()
    assert installed.read_text().strip() == "ok"
    variant = installed.parent.name
    output = log.read_text(errors="replace")
    assert "SHA256 is OK" in output and "mtree is OK" in output, output
    assert f"using runtime '{variant}'" in output
    assert hashlib.sha256(managed_umu.read_bytes()).hexdigest() == initial_hash
    assert hashlib.sha256((runner / "proton").read_bytes()).hexdigest() == proton_hash
    assert umu.resolve_umu() == str(managed_umu)
    print(f"PASS: upstream retry installed verified {variant} and ran Windows PE", flush=True)


if __name__ == "__main__":
    main()
