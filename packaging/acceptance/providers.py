"""Live official catalog, verified provider install, launch and removal."""
import os
import sys
import time
from pathlib import Path

from gameunfold.runners import umu
from gameunfold.runners.cachyos_catalog import list_cachyos_releases
from gameunfold.runners.cachyos_install import install_cachyos
from gameunfold.runners.launch import build_launch, execute
from gameunfold.runners.proton import valid_proton
from gameunfold.runners.providers import install_provider, list_provider
from gameunfold.runners.releases import remove
from gameunfold.storage.paths import Paths

# Pinned evidence targets, looked up through the actual production catalogs.
FIXTURES = {
    "cachyos": (
        "proton-cachyos-11.0-20261015-slr-x86_64.tar.xz", 347335620,
        "35e16eab636724e3ed7aa8e2dbc33eb8e102e0c63bbc28b5a39af544c75d5bd3",
    ),
    "umu": (
        "UMU-Proton-11.0-2e-x86_64.tar.gz", 507503745,
        "6c5c2fdcef91c5c2a604625ce75008e5a3bada1a5a3317db6dbff2f33211aa9a",
    ),
}
LAUNCHER = umu.UmuRelease(
    "1.4.4", 430080, "eb590691841f7fad3fc3ad8fd5db4ccb87849fe7948e62b28ece7a4ee48cc851",
)


def main():
    provider, directory, executable = sys.argv[1:]
    root, game = Path(directory).resolve(strict=True), Path(executable).resolve(strict=True)
    assert root.is_dir() and not any(root.iterdir())
    assert game.is_relative_to(root.parent)
    assert os.environ.get("DISPLAY") and os.environ.get("XAUTHORITY")
    for key in ("HOME", "XDG_CONFIG_HOME", "XDG_DATA_HOME", "XDG_CACHE_HOME",
                "XDG_STATE_HOME", "XDG_RUNTIME_DIR"):
        folder = root / key.lower()
        folder.mkdir(mode=0o700)
        os.environ[key] = str(folder)
    os.environ.pop("DBUS_SESSION_BUS_ADDRESS", None)
    paths = Paths.discover()
    paths.prepare()
    assert not umu.is_flatpak()
    assert LAUNCHER in umu.list_releases(), "Pinned UMU launcher absent from live catalog"
    executable = umu.install(LAUNCHER, umu.managed_umu_root(), lambda: False, lambda _: None)
    umu.select_version(LAUNCHER.version)
    assert umu.resolve_umu() == str(executable)
    if provider == "cachyos":
        catalog, installer = list_cachyos_releases(), install_cachyos
    else:
        assert provider == "umu"
        catalog, installer = list_provider("umu"), install_provider
    archive, size, sha256 = FIXTURES[provider]
    release, = [item for item in catalog if item.archive == archive]
    assert (release.size, release.sha256, release.architecture) == (size, sha256, "x86_64")
    print(f"PASS: official live catalog {provider}: {archive}, {size}, {sha256}", flush=True)
    managed = paths.data / "provider-fixtures"
    progress = []

    def cancel_progress(value):
        progress.append(value)

    try:
        installer(release, managed, lambda: bool(progress), cancel_progress)
    except InterruptedError:
        assert progress and progress[-1] < 90
    else:
        raise AssertionError("Download was not cancelled")
    assert not (managed / release.directory).exists()
    assert not list(managed.glob(".install-*"))
    print("PASS: actual download cancelled without publishing or leaving staging", flush=True)

    def report(value):
        if value != 100 and value % 10:
            return
        print(f"{provider} install: {value}%", flush=True)

    runner = installer(release, managed, lambda: False, report)
    assert runner == managed / release.directory and valid_proton(runner)
    assert not list(managed.glob(".install-*"))
    print("PASS: real provider archive verified and installed", flush=True)
    plan = build_launch(
        game, runner, paths.data / "prefixes", (), "system",
        persistent_prefix=root / "prefix",
    )
    assert plan.command[0] == str(executable)
    assert plan.environment["PROTONPATH"] == str(runner)
    marker = game.parent / "launch-result.txt"
    assert not marker.exists()
    log = root / "provider-launch.log"
    deadline = time.monotonic() + 1500
    started = []
    try:
        code = execute(plan, managed, log, lambda: time.monotonic() >= deadline, started.append)
    finally:
        if log.is_file():
            print(log.read_text(errors="replace"), flush=True)
    assert code == 0 and started and time.monotonic() < deadline
    assert marker.read_text(encoding="ascii") == "GU_GAMEUNFOLD_LAUNCH_OK"
    print("PASS: real Windows PE through selected provider", flush=True)
    for preferred, references in ((str(runner), None), ("", lambda _: ["fixture game"])):
        try:
            remove(runner, managed, preferred, references=references)
        except ValueError:
            assert valid_proton(runner)
        else:
            raise AssertionError("Protected provider removed")
    # The test explicitly releases its own synthetic reference. No user library is touched.
    remove(runner, managed, "", references=lambda _: [])
    assert not runner.exists()
    assert (root / "prefix").is_dir()
    assert umu.resolve_umu() == str(executable)
    print("PASS: provider removal guards and explicit unreferenced removal", flush=True)


if __name__ == "__main__":
    main()
