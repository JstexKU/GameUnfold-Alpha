"""Native Bubblewrap checks; never substitute a fake namespace for a passing test."""
import os
import shutil
import socket
import subprocess
import sys
import time

import pytest

from gameunfold.graphics.simulation import NVIDIA
from gameunfold.runners.launch import build_launch, execute


def unavailable(reason):
    if os.environ.get("GU_REQUIRE_PID_NAMESPACE") == "1":
        pytest.fail(reason)
    pytest.skip(reason)


@pytest.fixture(scope="module")
def native_bwrap():
    wrapper = shutil.which("bwrap")
    if not wrapper:
        unavailable("Bubblewrap is not installed")
    probe = subprocess.run(
        [wrapper, "--unshare-pid", "--die-with-parent", "--dev-bind", "/", "/",
         "--proc", "/proc", "--", sys.executable, "-c",
         "import os; print(os.readlink('/proc/self/ns/pid'))"],
        capture_output=True, text=True, timeout=10, check=False,
    )
    if probe.returncode != 0:
        reason = probe.stderr.strip()
        if any(token in reason.lower() for token in (
            "operation not permitted", "permission denied", "not allowed",
            "user namespaces", "namespace disabled",
        )):
            unavailable(f"Bubblewrap namespace unavailable: {reason}")
        pytest.fail(f"Unexpected Bubblewrap probe failure: {reason}")
    assert probe.stdout.strip() != os.readlink("/proc/self/ns/pid")
    return wrapper


def native_plan(tmp_path, monkeypatch, script, wrapper, *, network=False, readonly=False):
    runner = tmp_path / "proton"
    (runner / "files/bin").mkdir(parents=True)
    (runner / "files/bin/wine").touch()
    (runner / "proton").touch()
    (runner / "proton").chmod(0o700)
    exe = tmp_path / "demo.exe"
    exe.write_bytes(b"MZ")
    umu = tmp_path / "umu-run"
    umu.write_text(f"#!{sys.executable}\n{script}\n")
    umu.chmod(0o700)
    monkeypatch.setenv("PATH", str(tmp_path) + os.pathsep + os.environ.get("PATH", os.defpath))
    plan = build_launch(exe, runner, tmp_path / "prefixes", (NVIDIA,),
                        isolate_processes=True, isolate_network=network, readonly_host=readonly)
    assert plan.command[0] == wrapper
    return plan


def test_native_pid_namespace_and_exit(native_bwrap, tmp_path, monkeypatch):
    script = "import os; print(os.readlink('/proc/self/ns/pid')); raise SystemExit(7)"
    plan = native_plan(tmp_path, monkeypatch, script, native_bwrap)
    log = tmp_path / "launch.log"
    assert execute(plan, tmp_path / "managed", log, lambda: False, lambda _: None) == 7
    namespaces = [line for line in log.read_text().splitlines() if line.startswith("pid:[")]
    assert len(namespaces) == 1
    assert namespaces[0] != os.readlink("/proc/self/ns/pid")


def test_native_cancel_contains_detached_child(native_bwrap, tmp_path, monkeypatch):
    monkeypatch.setattr("gameunfold.runners.launch.TERMINATION_GRACE", 0.3)
    heartbeat = tmp_path / "heartbeat"
    child = (
        "import time; from pathlib import Path\n"
        f"p = Path({str(heartbeat)!r})\n"
        "for i in range(200):\n"
        "    p.write_text(str(i)); time.sleep(0.05)\n"
    )
    script = (
        "import subprocess, sys, time\n"
        f"subprocess.Popen([sys.executable, '-c', {child!r}], start_new_session=True)\n"
        "time.sleep(10)\n"
    )
    plan = native_plan(tmp_path, monkeypatch, script, native_bwrap)
    start = time.monotonic()
    result = execute(
        plan, tmp_path / "managed", tmp_path / "cancel.log",
        lambda: heartbeat.exists() or time.monotonic() - start > 5,
        lambda _: None,
    )
    assert heartbeat.exists(), "Detached child did not start"
    assert result != 0
    assert time.monotonic() - start < 9
    time.sleep(0.2)
    last = heartbeat.read_text()
    time.sleep(0.3)
    assert heartbeat.read_text() == last, "Detached child survived namespace shutdown"


def test_native_network_namespace_blocks_host_loopback(native_bwrap, tmp_path, monkeypatch):
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        listener.listen()
        port = listener.getsockname()[1]
        with socket.create_connection(("127.0.0.1", port), timeout=2):
            pass
        script = (
            "import os, socket\n"
            "print(os.readlink('/proc/self/ns/net'))\n"
            "with socket.socket() as client:\n"
            "    client.settimeout(2)\n"
            f"    assert client.connect_ex(('127.0.0.1', {port})) != 0\n"
            "print('host loopback unreachable')\n"
        )
        plan = native_plan(tmp_path, monkeypatch, script, native_bwrap, network=True)
        log = tmp_path / "network.log"
        assert execute(plan, tmp_path / "managed", log, lambda: False, lambda _: None) == 0
        lines = log.read_text().splitlines()
        namespaces = [line for line in lines if line.startswith("net:[")]
        assert len(namespaces) == 1
        assert namespaces[0] != os.readlink("/proc/self/ns/net")
        assert "host loopback unreachable" in lines


def test_native_readonly_host_and_writable_prefix(native_bwrap, tmp_path, monkeypatch):
    personal = tmp_path / "personal.txt"
    personal.write_text("original")
    script = (
        "import errno, os; from pathlib import Path\n"
        f"personal = Path({str(personal)!r})\n"
        "assert personal.read_text() == 'original'\n"
        "prefix = Path(os.environ['WINEPREFIX'])\n"
        "(prefix / 'writable.txt').write_text('ok')\n"
        "(prefix / 'link').symlink_to(personal)\n"
        "for target in (personal, prefix / 'link'):\n"
        "    try:\n"
        "        target.write_text('changed')\n"
        "    except OSError as error:\n"
        "        assert error.errno in (errno.EROFS, errno.EACCES, errno.EPERM)\n"
        "    else:\n"
        "        raise AssertionError('host write unexpectedly succeeded')\n"
    )
    plan = native_plan(tmp_path, monkeypatch, script, native_bwrap, readonly=True)
    log = tmp_path / "readonly.log"
    assert execute(plan, tmp_path / "managed", log, lambda: False, lambda _: None) == 0
    assert personal.read_text() == "original"
    assert (plan.prefix / "writable.txt").read_text() == "ok"
