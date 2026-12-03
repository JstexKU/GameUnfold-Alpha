"""Native cold setup, network-isolated warm launch, cancellation and recovery."""
import hashlib
import json
import os
import socket
import sys
import time
from pathlib import Path

from gameunfold.runners import runtime, umu
from gameunfold.runners.launch import build_launch, execute
from gameunfold.runners.releases import managed_lock
from gameunfold.storage.paths import Paths

RELEASE = umu.UmuRelease(
    "1.4.4", 430080, "eb590691841f7fad3fc3ad8fd5db4ccb87849fe7948e62b28ece7a4ee48cc851",
)
MARKER = "GU_GAMEUNFOLD_LAUNCH_OK"


def digest(path):
    with path.open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def evidence(root, runner):
    # Inspect only this job's disposable upstream runtime, not personal Steam data.
    result = {}
    directory = runtime.runtime_root()
    assert directory == root / "xdg_data_home/umu"
    # The cold fixture starts with no runtime, so exactly one installed
    # variant must match the runtime selected in the actual upstream log.
    variants = runtime.observed_runtimes()
    print(f"Observed runtime directories: {variants}", flush=True)
    assert len(variants) == 1, variants
    variant, = variants
    cold_log = (root / "cold.log").read_text(errors="replace")
    assert f"using runtime '{variant}'" in cold_log, (variant, cold_log)
    selected = directory / variant
    for name in (".installed.ok", "VERSIONS.txt", "_v2-entry-point"):
        path = selected / name
        assert path.is_file(), path
        result[f"{variant}/{name}"] = digest(path)
    assert (selected / ".installed.ok").read_text().strip() == "ok"
    result["managed-umu"] = digest(Path(umu.resolve_umu()))
    result["proton"] = digest(runner / "proton")
    return result


def run(root, runner, game, name, *, cancel=False, timeout=240):
    marker = game.parent / "launch-result.txt"
    marker.unlink(missing_ok=True)
    plan = build_launch(
        game, runner, Paths.discover().data / "prefixes", (), "system",
        persistent_prefix=root / "prefix",
        isolate_processes=cancel,
    )
    assert "UMU_NO_RUNTIME" not in plan.environment
    assert "UMU_FOLDERS_PATH" not in plan.environment
    if name == "cold":
        assert "UMU_RUNTIME_UPDATE" not in plan.environment
    else:
        assert plan.environment["UMU_RUNTIME_UPDATE"] == "0"
    deadline = time.monotonic() + timeout
    started = []
    quiet = []
    cancelled_on_marker = False

    def stop():
        nonlocal cancelled_on_marker
        # The fixture closes the marker before entering a long Sleep.
        if cancel and marker.exists() and marker.read_text(encoding="ascii") == MARKER:
            cancelled_on_marker = True
        return cancelled_on_marker or time.monotonic() >= deadline

    log = root / f"{name}.log"
    try:
        code = execute(plan, root / "manager-lock", log, stop, started.append, after=quiet.append)
    finally:
        if log.is_file():
            print(log.read_text(errors="replace"), flush=True)
    assert started and time.monotonic() < deadline, (name, code, started)
    assert marker.read_text(encoding="ascii") == MARKER
    if cancel:
        assert cancelled_on_marker and code != 0 and quiet == [False], (code, quiet)
        # The manager lock must have been released after namespace cancellation.
        with managed_lock(root / "manager-lock"):
            pass
    else:
        assert code == 0, (name, code)
    print(f"PASS: real Windows PE {name}", flush=True)


def main():
    mode, directory, proton, normal, slow = sys.argv[1:]
    assert mode in ("online", "offline")
    root, runner, game, slow_game = (
        Path(p).resolve(strict=True) for p in (directory, proton, normal, slow)
    )
    assert root.is_dir() and all(p.is_relative_to(root.parent) for p in (runner, game, slow_game))
    assert os.environ.get("DISPLAY") and os.environ.get("XAUTHORITY")
    for key in ("HOME", "XDG_CONFIG_HOME", "XDG_DATA_HOME", "XDG_CACHE_HOME",
                "XDG_STATE_HOME", "XDG_RUNTIME_DIR"):
        folder = root / key.lower()
        if mode == "online":
            folder.mkdir(mode=0o700)
        else:
            assert folder.is_dir()
        os.environ[key] = str(folder)
    os.environ.pop("DBUS_SESSION_BUS_ADDRESS", None)
    assert not umu.is_flatpak()
    state = root / "runtime-evidence.json"
    if mode == "online":
        assert not runtime.runtime_root().exists()
        Paths.discover().prepare()
        assert runtime.update_policy() == "auto"
        exe = umu.install(RELEASE, umu.managed_umu_root(), lambda: False, lambda _: None)
        umu.select_version(RELEASE.version)
        assert umu.resolve_umu() == str(exe)
        run(root, runner, game, "cold", timeout=1500)
        state.write_text(json.dumps(evidence(root, runner), sort_keys=True))
        (root / "online-netns").write_text(os.readlink("/proc/self/ns/net"))
        runtime.set_update_policy("disabled")
        print("PASS: cold Runtime setup and saved update preference", flush=True)
        return
    assert os.readlink("/proc/self/ns/net") != (root / "online-netns").read_text()
    assert {name for _, name in socket.if_nameindex()} == {"lo"}
    print("PASS: isolated network namespace, only loopback", flush=True)
    assert runtime.update_policy() == "disabled"
    original = json.loads(state.read_text())
    assert evidence(root, runner) == original
    run(root, runner, game, "offline")
    assert evidence(root, runner) == original
    run(root, runner, slow_game, "cancel", cancel=True)
    assert evidence(root, runner) == original
    run(root, runner, game, "recovery")
    assert evidence(root, runner) == original
    runtime.set_update_policy("auto")
    assert runtime.launch_options() == {}
    assert evidence(root, runner) == original
    print("PASS: native offline runtime, cancellation, recovery and policy rollback", flush=True)


if __name__ == "__main__":
    main()
