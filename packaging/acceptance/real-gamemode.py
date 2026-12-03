"""Exercise production launch planning against a real isolated GameMode service."""
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

from gameunfold.runners.launch import build_launch, execute
from gameunfold.runners.overlay import tool_status

root = Path.home() / "gamemode-probe"
assert os.geteuid() != 0
assert os.statvfs("/sys").f_flag & os.ST_RDONLY
assert os.environ["DBUS_SESSION_BUS_ADDRESS"].startswith("unix:")
assert "DBUS_SYSTEM_BUS_ADDRESS" not in os.environ
root.mkdir()
config = Path(os.environ["XDG_CONFIG_HOME"])
config.mkdir(parents=True, exist_ok=True)
(config / "gamemode.ini").write_text(
    "[general]\nrenice=0\nioprio=off\nsoftrealtime=off\ninhibit_screensaver=0\n"
)
daemon = shutil.which("gamemoded")
wrapper = shutil.which("gamemoderun")
assert daemon and wrapper, f"GameMode executables unavailable: daemon={daemon}, wrapper={wrapper}"
client = Path("/usr/local/bin/gu-gamemode-query")
assert client.is_file()


def query():
    result = subprocess.run([str(client)], capture_output=True, text=True, check=True, timeout=5)
    return int(result.stdout.strip().removeprefix("GU_GAMEMODE_CLIENT_STATUS="))


def await_status(expected):
    deadline = time.monotonic() + 20
    while time.monotonic() < deadline:
        value = query()
        if value == expected:
            return
        time.sleep(0.2)
    raise AssertionError(f"GameMode status {value}, expected {expected}")


def await_owner(process):
    deadline = time.monotonic() + 15
    while time.monotonic() < deadline:
        assert process.poll() is None, "GameMode daemon exited"
        reply = subprocess.run(
            ["dbus-send", "--session", "--print-reply", "--dest=org.freedesktop.DBus",
             "/org/freedesktop/DBus", "org.freedesktop.DBus.NameHasOwner",
             "string:com.feralinteractive.GameMode"],
            capture_output=True, text=True, check=True, timeout=3,
        )
        if "boolean true" in reply.stdout:
            return
        time.sleep(0.2)
    raise AssertionError("GameMode never acquired its private bus name")


# This executable stands in for UMU only. The actual GameMode wrapper, client
# preload, daemon and D-Bus requests are never mocked.
fixture = root / "bin"
fixture.mkdir()
umu = fixture / "umu-run"
shutil.copyfile(client, umu)
umu.chmod(0o700)
os.environ["PATH"] = str(fixture) + os.pathsep + os.environ["PATH"]
exe = root / "fixture.exe"
exe.write_bytes(b"MZ synthetic fixture, never executed")
runner = root / "proton"
(runner / "files/bin").mkdir(parents=True)
(runner / "proton").write_text("#!/bin/sh\nexit 1\n")
(runner / "proton").chmod(0o700)
(runner / "files/bin/wine").touch()

with (root / "daemon.log").open("wb") as output:
    process = subprocess.Popen([daemon], stdout=output, stderr=subprocess.STDOUT)
    try:
        await_owner(process)
        await_status(0)
        print("Initial service status: inactive", flush=True)
        for enabled, expected in ((False, 0), (True, 2), (False, 0)):
            plan = build_launch(
                exe, runner, root / "prefixes", (), preference="system",
                gamemode=enabled, arguments=(str(expected),),
            )
            assert plan.command[0] == (wrapper if enabled else str(umu))
            assert plan.environment["DBUS_SESSION_BUS_ADDRESS"] == os.environ["DBUS_SESSION_BUS_ADDRESS"]
            log = root / f"launch-{enabled}-{time.monotonic_ns()}.log"
            deadline = time.monotonic() + 25
            code = execute(
                plan, root / "managed", log, lambda deadline=deadline: time.monotonic() >= deadline,
                lambda _pid: None,
            )
            report = log.read_text()
            print(report, flush=True)
            assert code == 0 and f"GU_GAMEMODE_CLIENT_STATUS={expected}" in report
            await_status(0)
            assert process.poll() is None
        print("Read-only application tool diagnostics:", tool_status(), flush=True)
        print("PASS: actual GameMode registration and release through production launch")
    finally:
        process.terminate()
        try:
            process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()
        output.flush()
        print((root / "daemon.log").read_text(errors="replace"), file=sys.stderr)
