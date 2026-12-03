"""Real UMU/Proton Windows environment acceptance, isolated per-game records."""
import hashlib
import io
import os
import shutil
import sqlite3
import sys
import time
from contextlib import closing
from pathlib import Path

from gameunfold.library.environment import EnvironmentVariable, GameEnvironment
from gameunfold.library.local import Library
from gameunfold.runners import umu
from gameunfold.runners.launch import BoundedLog, build_launch, execute
from gameunfold.runners.trust import environment_trust_signature, trust_signature
from gameunfold.storage.paths import Paths

RELEASE = umu.UmuRelease(
    "1.4.4", 430080, "eb590691841f7fad3fc3ad8fd5db4ccb87849fe7948e62b28ece7a4ee48cc851",
)


def main():
    root, runner, executable = (Path(p).resolve(strict=True) for p in sys.argv[1:])
    assert root.is_dir() and not any(root.iterdir())
    assert runner.is_relative_to(root.parent) and executable.is_relative_to(root.parent)
    assert os.geteuid() != 0 and os.environ.get("DISPLAY") and os.environ.get("XAUTHORITY")
    for key in ("HOME", "XDG_CONFIG_HOME", "XDG_DATA_HOME", "XDG_CACHE_HOME",
                "XDG_STATE_HOME", "XDG_RUNTIME_DIR"):
        directory = root / key.lower()
        directory.mkdir(mode=0o700)
        os.environ[key] = str(directory)
    os.environ.pop("DBUS_SESSION_BUS_ADDRESS", None)
    paths = Paths.discover()
    paths.prepare()
    launcher = umu.install(RELEASE, umu.managed_umu_root(), lambda: False, lambda _: None)
    umu.select_version(RELEASE.version)
    assert umu.resolve_umu() == str(launcher)
    launcher_digest = hashlib.sha256(launcher.read_bytes()).hexdigest()
    library = Library(paths.data / "library.sqlite3")
    store = GameEnvironment(library.path.with_suffix(".environment.sqlite3"))
    entries = (EnvironmentVariable("DXVK_HUD", "fps,frametimes"),
               EnvironmentVariable("GU_DISABLED_FIXTURE", "GU_DISABLED_VALUE", False))
    for name in ("Enabled", "Plain"):
        folder = root / name
        folder.mkdir()
        exe = folder / "Demo.exe"
        shutil.copyfile(executable, exe)
        library.save(name, exe)
    first, second = library.list()
    assert (first.title, second.title) == ("Enabled", "Plain")
    store.save(library, first, (), entries)
    assert store.get(first.prefix_key) == entries and store.get(second.prefix_key) == ()
    for game, mode, marker in ((first, "enabled", "GU_WINDOWS_ENV_ENABLED_OK"),
                               (second, "plain", "GU_WINDOWS_ENV_PLAIN_OK")):
        values = store.get(game.prefix_key)
        plan = build_launch(
            Path(game.executable), runner, paths.data / "prefixes", (), "system",
            persistent_prefix=root / f"prefix-{mode}", isolate_processes=True,
            environment_entries=values, arguments=(mode,),
        )
        assert plan.command[0] == shutil.which("bwrap") and str(launcher) in plan.command
        assert "GU_DISABLED_FIXTURE" not in plan.environment
        assert ("DXVK_HUD" in plan.environment) == bool(values)
        signature = trust_signature(plan.identities, plan.prefix, mode)
        bound = environment_trust_signature(signature, {"DXVK_HUD": "fps,frametimes"} if values else {})
        assert bound != environment_trust_signature(signature, {"DXVK_HUD": "changed"})
        assert "fps,frametimes" not in bound
        result_file = Path(game.executable).parent / "env-result.txt"
        assert not result_file.exists()
        deadline = time.monotonic() + 1500
        log = root / f"{mode}.log"
        started = []
        code = execute(plan, root / "manager-lock", log,
                       lambda deadline=deadline: time.monotonic() >= deadline, started.append)
        report = log.read_text(errors="replace")
        assert "fps,frametimes" not in report and "GU_DISABLED_VALUE" not in report
        print(report, flush=True)
        assert code == 0 and started and time.monotonic() < deadline
        assert result_file.is_file(), "Windows PE did not create its independent result file"
        raw = result_file.read_bytes()
        expected = (b"GU_ENV_ECHO=fps,frametimes\n" if values else b"") + marker.encode() + b"\n"
        assert raw == expected, "Windows PE reported: " + raw.decode("ascii", errors="replace")
        if values:
            # The Wine GUI launch may not forward a Windows console to the captured pipe.
            # Verify the exact real Windows bytes through the production pipe/log redactor
            # independently, and report whether the live console was actually captured.
            assert tuple(plan.private_values) == ("fps,frametimes",)
            output = io.BytesIO()
            bounded = BoundedLog(output, plan.private_values)
            read_fd, write_fd = os.pipe()
            try:
                os.write(write_fd, raw)
                os.close(write_fd)
                write_fd = None
                os.set_blocking(read_fd, False)
                assert not bounded.drain(read_fd, 1)
                bounded.finish(0)
            finally:
                if write_fd is not None:
                    os.close(write_fd)
                os.close(read_fd)
            replay = output.getvalue()
            assert b"GU_ENV_ECHO=[redacted]" in replay and b"fps,frametimes" not in replay
            if "GU_ENV_ECHO=" in report:
                assert "GU_ENV_ECHO=[redacted]" in report
                print("PASS: live Windows console echo redacted", flush=True)
            else:
                print("NOTE: Windows console not forwarded; actual PE report replay redaction passed", flush=True)
        else:
            assert "GU_ENV_ECHO=" not in report
        print(f"PASS: {mode} Windows environment through actual UMU/Proton/Bubblewrap", flush=True)
    # The ordinary library backup is deliberately not a secret/environment export.
    backup = root / "library-backup.sqlite3"
    with closing(sqlite3.connect(library.path)) as source, closing(sqlite3.connect(backup)) as dest:
        source.backup(dest)
    assert b"fps,frametimes" not in backup.read_bytes()
    assert GameEnvironment(store.path).get(first.prefix_key) == entries
    assert GameEnvironment(store.path).get(second.prefix_key) == ()
    assert hashlib.sha256(launcher.read_bytes()).hexdigest() == launcher_digest
    print("PASS: real Windows per-game environment, disabled entries, isolation and log redaction")


if __name__ == "__main__":
    main()
