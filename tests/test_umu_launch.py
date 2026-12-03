import os
import sys
import time
from dataclasses import replace

import pytest

from gameunfold.graphics.simulation import AMD, NVIDIA, NVIDIA2
from gameunfold.library.environment import EnvironmentVariable
from gameunfold.runners.diagnose import analyze_log
from gameunfold.runners.launch import OutputRedactor, build_launch, execute, inherited_environment
from gameunfold.runners.releases import remove
from gameunfold.runners.runtime import set_update_policy
from gameunfold.storage.save_automatic import backup_changed
from gameunfold.storage.save_backups import SaveBackups


@pytest.fixture
def inputs(tmp_path, monkeypatch):
    runner = tmp_path / "GE-Proton-test"
    (runner / "files/bin").mkdir(parents=True)
    (runner / "files/bin/wine").touch()
    (runner / "proton").touch()
    (runner / "proton").chmod(0o755)
    executable = tmp_path / "Game with spaces.exe"
    executable.write_bytes(b"MZexample")
    for name in ("umu-run", "gamemoderun", "mangohud"):
        tool = tmp_path / name
        tool.write_text("#!/bin/sh\nexit 0\n")
        tool.chmod(0o700)
    monkeypatch.setattr("gameunfold.runners.launch.shutil.which", lambda name: str(tmp_path / name))
    return executable, runner, tmp_path / "prefixes"


def test_build_direct(inputs):
    plan = build_launch(*inputs, (NVIDIA,), inherited={"PATH": "/bin", "WINEPREFIX": "/old", "UMU_LOG": "1"})
    assert plan.command == (str(inputs[0].parent / "umu-run"), str(inputs[0]))
    assert plan.environment["WINEPREFIX"] == str(plan.prefix)
    assert plan.environment["PROTONPATH"] == str(inputs[1])
    assert plan.environment["GAMEID"] == "umu-default"
    assert plan.cwd == inputs[0].parent
    assert "DRI_PRIME" not in plan.environment
    assert "UMU_LOG" not in plan.environment
    assert not plan.prefix.exists()


def test_runtime_update_policy_applies_only_to_explicit_preference(inputs, tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    monkeypatch.setattr("gameunfold.runners.runtime.is_flatpak", lambda: False)
    inherited = {"UMU_RUNTIME_UPDATE": "0", "UMU_NO_RUNTIME": "1", "UMU_FOLDERS_PATH": "/outside"}
    plan = build_launch(*inputs, (NVIDIA,), inherited=inherited)
    assert not set(inherited) & plan.environment.keys()
    set_update_policy("disabled")
    plan = build_launch(*inputs, (NVIDIA,), inherited=inherited)
    assert plan.environment["UMU_RUNTIME_UPDATE"] == "0"
    assert "UMU_NO_RUNTIME" not in plan.environment
    assert "UMU_FOLDERS_PATH" not in plan.environment
    set_update_policy("auto")
    assert "UMU_RUNTIME_UPDATE" not in build_launch(*inputs, (NVIDIA,)).environment


def test_build_hybrid(inputs):
    plan = build_launch(*inputs, (AMD, NVIDIA), gamemode=True, mangohud=True,
                        inherited={"DRI_PRIME": "1", "UMU_NO_PROTON": "1"})
    assert plan.command[0] == str(inputs[0].parent / "gamemoderun")
    assert plan.environment["MANGOHUD"] == "1"
    assert plan.environment["__NV_PRIME_RENDER_OFFLOAD"] == "1"
    assert "DRI_PRIME" not in plan.environment
    assert "UMU_NO_PROTON" not in plan.environment


def test_missing_umu(inputs, monkeypatch):
    monkeypatch.setattr("gameunfold.runners.launch.shutil.which", lambda _name: None)
    with pytest.raises(ValueError, match="umu-run"):
        build_launch(*inputs, (NVIDIA,))


def test_bad_exe(inputs):
    inputs[0].write_bytes(b"invalid")
    with pytest.raises(ValueError, match="signature"):
        build_launch(*inputs, (NVIDIA,))


def test_gpu_block(inputs):
    with pytest.raises(ValueError, match="GPU selection blocked"):
        build_launch(*inputs, (NVIDIA, NVIDIA2))


def test_prefix_identity(inputs):
    first = build_launch(*inputs, (NVIDIA,))
    assert first.prefix == build_launch(*inputs, (NVIDIA,)).prefix
    other = inputs[0].with_name("other.exe")
    other.write_bytes(b"MZ")
    assert first.prefix != build_launch(other, *inputs[1:], (NVIDIA,)).prefix


def test_execute_and_log(inputs, tmp_path):
    plan = build_launch(*inputs, (NVIDIA,), inherited=dict(os.environ))
    plan = replace(plan, command=(sys.executable, "-c", "print('hello')"))
    log = tmp_path / "logs/test.log"
    pids = []
    assert execute(plan, tmp_path / "managed", log, lambda: False, pids.append) == 0
    assert pids and "hello" in log.read_text()
    assert log.stat().st_mode & 0o777 == 0o600
    assert plan.prefix.is_dir()


def test_cancel_and_lock(inputs, tmp_path):
    plan = build_launch(*inputs, (NVIDIA,), inherited=dict(os.environ))
    plan = replace(plan, command=(sys.executable, "-c", "import time; time.sleep(60)"))
    pids = []

    def started(pid):
        with pytest.raises(BlockingIOError):
            remove(plan.runner, tmp_path, "")
        pids.append(pid)

    result = execute(plan, tmp_path, tmp_path / "stop.log", lambda: bool(pids), started)
    assert result != 0
    assert pids


def test_cancel_before_start(inputs, tmp_path):
    plan = build_launch(*inputs, (NVIDIA,))
    with pytest.raises(InterruptedError):
        execute(plan, tmp_path, tmp_path / "never.log", lambda: True, lambda _pid: None)
    assert not plan.prefix.exists()


def test_persistent_prefix_and_winetricks(inputs, tmp_path):
    prefix = tmp_path / "stable/prefix"
    plan = build_launch(*inputs, (NVIDIA,), persistent_prefix=prefix)
    assert plan.prefix == prefix
    assert plan.environment["WINEPREFIX"] == str(prefix)
    tricks = build_launch(*inputs, (NVIDIA,), persistent_prefix=prefix, winetricks=("corefonts",))
    assert tricks.command == (str(inputs[0].parent / "umu-run"), "winetricks", "corefonts")
    with pytest.raises(ValueError, match="Unsupported"):
        build_launch(*inputs, (NVIDIA,), persistent_prefix=prefix, winetricks=("bad",))
    with pytest.raises(ValueError, match="Unsupported"):
        build_launch(*inputs, (NVIDIA,), winetricks=("corefonts",))


def test_prepare_under_lock(inputs, tmp_path):
    plan = build_launch(*inputs, (NVIDIA,))
    plan = replace(plan, command=(sys.executable, "-c", "print('test')"))
    root = tmp_path / "managed"
    prepared = []

    def prepare():
        with pytest.raises(BlockingIOError):
            remove(plan.runner, root, "")
        prepared.append(True)

    assert execute(
        plan, root, tmp_path / "prepared.log", lambda: False, lambda _pid: None, prepare=prepare,
    ) == 0
    assert prepared


def test_launch_arguments_are_not_shell_commands(inputs):
    arguments = ("-name", "a b", ";", "$(not-executed)")
    plan = build_launch(*inputs, (NVIDIA,), arguments=arguments)
    assert plan.command[2:] == arguments


def test_proton_logging_explicit_opt_in(inputs, tmp_path):
    inherited = {"PROTON_LOG": "1", "PROTON_LOG_DIR": "/old"}
    plan = build_launch(*inputs, (NVIDIA,), inherited=inherited)
    assert "PROTON_LOG" not in plan.environment
    assert "PROTON_LOG_DIR" not in plan.environment
    directory = tmp_path / "private"
    plan = build_launch(*inputs, (NVIDIA,), proton_log_dir=directory, inherited=inherited)
    assert plan.environment["PROTON_LOG"] == "1"
    assert plan.environment["PROTON_LOG_DIR"] == str(directory)


def test_inherited_credentials_filtered(inputs):
    env = {
        "PATH": "/bin", "DISPLAY": ":0", "SSH_AUTH_SOCK": "/secret/socket",
        "GITHUB_TOKEN": "secret", "EXAMPLE_API_KEY": "secret",
    }
    plan = build_launch(*inputs, (NVIDIA,), inherited=env)
    assert plan.environment["DISPLAY"] == ":0"
    assert plan.environment["PATH"] == "/bin"
    assert not {"SSH_AUTH_SOCK", "GITHUB_TOKEN", "EXAMPLE_API_KEY"} & plan.environment.keys()


def test_changed_executable_blocks_before_prepare(inputs, tmp_path):
    plan = build_launch(*inputs, (NVIDIA,))
    inputs[0].write_bytes(b"MZchanged")
    prepared = []
    with pytest.raises(ValueError, match="Launch file changed"):
        execute(plan, tmp_path / "managed", tmp_path / "never.log", lambda: False,
                lambda _pid: None, prepare=lambda: prepared.append(True))
    assert not prepared
    assert not plan.prefix.exists()


def test_changed_runner_during_prepare_blocks_launch(inputs, tmp_path):
    plan = build_launch(*inputs, (NVIDIA,))

    def prepare():
        (inputs[1] / "proton").write_bytes(b"changed")

    with pytest.raises(ValueError, match="Launch file changed"):
        execute(plan, tmp_path / "managed", tmp_path / "never.log", lambda: False,
                lambda _pid: None, prepare=prepare)
    assert not (tmp_path / "never.log").exists()


def test_launch_header_does_not_record_arguments(inputs, tmp_path):
    plan = build_launch(*inputs, (NVIDIA,))
    plan = replace(plan, command=(sys.executable, "-c", "# private-token"))
    log = tmp_path / "private.log"
    assert execute(plan, tmp_path / "managed", log, lambda: False, lambda _pid: None) == 0
    assert "private-token" not in log.read_text()



def test_save_backup_lifecycle_under_lock(inputs, tmp_path):
    source = tmp_path / "saves"
    source.mkdir()
    (source / "slot").write_bytes(b"before")
    backups = SaveBackups(tmp_path / "backups")
    key = "a" * 32
    root = tmp_path / "managed"
    plan = build_launch(*inputs, (NVIDIA,))
    script = f"from pathlib import Path; Path({str(source / 'slot')!r}).write_bytes(b'after')"
    command = (sys.executable, "-c", script)
    plan = replace(plan, command=command)
    events = []

    def prepare():
        assert backup_changed(backups, key, (source,), lambda: False).created == 1
        events.append("before")

    def after(quiet):
        assert quiet
        with pytest.raises(BlockingIOError):
            remove(plan.runner, root, "")
        assert backup_changed(backups, key, (source,), lambda: False).created == 1
        events.append("after")

    assert execute(plan, root, tmp_path / "launch.log", lambda: False,
                   lambda _pid: events.append("started"), prepare=prepare, after=after) == 0
    assert events == ["before", "started", "after"]
    older, newer = reversed(backups.snapshots(key))
    assert (older / "files/slot").read_bytes() == b"before"
    assert (newer / "files/slot").read_bytes() == b"after"


def test_before_backup_failure_prevents_process_start(inputs, tmp_path):
    plan = build_launch(*inputs, (NVIDIA,))
    started = []
    after = []

    def prepare():
        raise OSError("backup failed")

    with pytest.raises(OSError, match="backup failed"):
        execute(plan, tmp_path / "managed", tmp_path / "never.log", lambda: False,
                started.append, prepare=prepare, after=after.append)
    assert not started and not after
    assert not (tmp_path / "never.log").exists()


def test_after_callback_not_quiet_on_nonzero_exit(inputs, tmp_path):
    plan = build_launch(*inputs, (NVIDIA,))
    plan = replace(plan, command=(sys.executable, "-c", "raise SystemExit(7)"))
    quiet = []
    assert execute(plan, tmp_path / "managed", tmp_path / "failed.log",
                   lambda: False, lambda _pid: None, after=quiet.append) == 7
    assert quiet == [False]


def test_environment_allowlist_and_relative_path():
    source = {
        "PATH": ":.:relative:/usr/bin:/home/user/.local/bin",
        "DISPLAY": ":0", "WAYLAND_DISPLAY": "wayland-0", "XDG_RUNTIME_DIR": "/run/user/1000",
        "PIPEWIRE_REMOTE": "pipewire-0", "PULSE_SERVER": "unix:/run/user/1000/pulse/native",
        "DBUS_SESSION_BUS_ADDRESS": "unix:path=/run/user/1000/bus", "LC_CTYPE": "C.UTF-8",
        "CUSTOM_SECRET": "secret", "LD_PRELOAD": "unexpected.so", "PYTHONPATH": "/unexpected",
        "BASH_ENV": "/unexpected", "VK_LAYER_PATH": "/unexpected", "LC_SECRET": "secret",
        "PROTONPATH": "/unexpected", "UMU_NO_RUNTIME": "1",
    }
    clean = inherited_environment(source)
    assert clean["PATH"] == "/usr/bin:/home/user/.local/bin"
    for key in ("DISPLAY", "WAYLAND_DISPLAY", "XDG_RUNTIME_DIR", "PIPEWIRE_REMOTE",
                "PULSE_SERVER", "DBUS_SESSION_BUS_ADDRESS", "LC_CTYPE"):
        assert clean[key] == source[key]
    assert not (set(source) - set(clean)) & {"DISPLAY", "PATH"}
    assert not {"CUSTOM_SECRET", "LD_PRELOAD", "PYTHONPATH", "BASH_ENV", "VK_LAYER_PATH",
                "LC_SECRET", "PROTONPATH", "UMU_NO_RUNTIME"} & clean.keys()
    assert inherited_environment({"PATH": ".:"})["PATH"] == os.defpath


def test_relative_umu_resolution_rejected(inputs, monkeypatch):
    monkeypatch.setattr("gameunfold.runners.launch.shutil.which", lambda _: "./umu-run")
    with pytest.raises(ValueError, match="umu-run"):
        build_launch(*inputs, (NVIDIA,))


@pytest.mark.parametrize("name", ["umu-run", "gamemoderun", "mangohud"])
def test_changed_launch_tool_blocks_start(inputs, tmp_path, name):
    plan = build_launch(*inputs, (NVIDIA,), gamemode=True, mangohud=True)
    tool = tmp_path / name
    started = []

    def prepare():
        tool.write_text("#!/bin/sh\nexit 7\n")

    with pytest.raises(ValueError, match="Launch file changed"):
        execute(plan, tmp_path / "managed", tmp_path / "never.log", lambda: False,
                started.append, prepare=prepare)
    assert not started
    assert not plan.prefix.exists()


def test_symlink_tool_retarget_detected(inputs, tmp_path):
    tool = tmp_path / "umu-run"
    target = tmp_path / "original-tool"
    tool.rename(target)
    tool.symlink_to(target)
    plan = build_launch(*inputs, (NVIDIA,))
    tool.unlink()
    tool.symlink_to(tmp_path / "gamemoderun")
    with pytest.raises(ValueError, match="Launch file changed"):
        execute(plan, tmp_path / "managed", tmp_path / "never.log", lambda: False,
                lambda _: None)
    assert not plan.prefix.exists()


def test_output_cap_drains_and_preserves_exit(inputs, tmp_path, monkeypatch):
    monkeypatch.setattr("gameunfold.runners.launch.MAX_LOG_BYTES", 8192)
    plan = build_launch(*inputs, (NVIDIA,))
    script = "import sys; sys.stdout.write('x' * 2000000); sys.stderr.write('end'); sys.exit(7)"
    plan = replace(plan, command=(sys.executable, "-c", script))
    log = tmp_path / "bounded.log"
    assert execute(plan, tmp_path / "managed", log, lambda: False, lambda _: None) == 7
    assert log.stat().st_size <= 8192
    assert "[GameUnfold: launch output truncated]" in log.read_text()
    result = analyze_log(log, infer_exit=True)
    assert result.truncated and result.exit_code == 7


def test_no_output_cap_marker_for_small_log(inputs, tmp_path):
    plan = build_launch(*inputs, (NVIDIA,))
    plan = replace(plan, command=(sys.executable, "-c", "print('small')"))
    log = tmp_path / "small.log"
    assert execute(plan, tmp_path / "managed", log, lambda: False, lambda _: None) == 0
    assert "small" in log.read_text()
    result = analyze_log(log, infer_exit=True)
    assert not result.truncated and result.exit_code == 0


def test_cancel_grace_survives_leader_exit(inputs, tmp_path, monkeypatch):
    monkeypatch.setattr("gameunfold.runners.launch.TERMINATION_GRACE", 0.8)
    ready = tmp_path / "ready"
    finished = tmp_path / "finished"
    child = (
        "import signal,time; from pathlib import Path; "
        f"signal.signal(signal.SIGTERM, lambda *_: (time.sleep(0.2), "
        f"Path({str(finished)!r}).touch(), exit(0))); "
        f"Path({str(ready)!r}).touch(); time.sleep(30)"
    )
    script = (
        "import subprocess,sys,time; "
        f"subprocess.Popen([sys.executable, '-c', {child!r}]); time.sleep(30)"
    )
    plan = replace(build_launch(*inputs, (NVIDIA,)), command=(sys.executable, "-c", script))
    quiet = []
    start = time.monotonic()
    code = execute(plan, tmp_path / "managed", tmp_path / "cancel.log",
                   lambda: ready.exists() or time.monotonic() - start > 5,
                   lambda _: None, after=quiet.append)
    assert code != 0
    assert finished.exists()
    assert quiet == [False]


def test_cancel_under_continuous_output(inputs, tmp_path, monkeypatch):
    monkeypatch.setattr("gameunfold.runners.launch.TERMINATION_GRACE", 0.2)
    monkeypatch.setattr("gameunfold.runners.launch.MAX_LOG_BYTES", 8192)
    script = "import os\nwhile True: os.write(1, b'x' * 65536)"
    plan = replace(build_launch(*inputs, (NVIDIA,)), command=(sys.executable, "-c", script))
    log = tmp_path / "cancel-output.log"
    start = time.monotonic()
    code = execute(plan, tmp_path / "managed", log,
                   lambda: time.monotonic() - start > 0.5, lambda _: None)
    assert code != 0
    assert log.stat().st_size <= 8192
    assert time.monotonic() - start < 10


def test_started_callback_failure_reaps_process_and_releases_lock(inputs, tmp_path):
    plan = replace(build_launch(*inputs, (NVIDIA,)),
                   command=(sys.executable, "-c", "import time; time.sleep(30)"))
    root = tmp_path / "managed"
    pids = []

    def fail(pid):
        pids.append(pid)
        raise RuntimeError("callback failed")

    with pytest.raises(RuntimeError, match="callback failed"):
        execute(plan, root, tmp_path / "failed-callback.log", lambda: False, fail)
    with pytest.raises(ProcessLookupError):
        os.kill(pids[0], 0)
    plan = replace(plan, command=(sys.executable, "-c", "pass"))
    assert execute(plan, root, tmp_path / "retry.log", lambda: False, lambda _: None) == 0


def test_cancel_immediately_before_popen(inputs, tmp_path):
    plan = build_launch(*inputs, (NVIDIA,))
    log = tmp_path / "late-cancel.log"
    started = []
    with pytest.raises(InterruptedError, match="cancelled"):
        execute(plan, tmp_path / "managed", log, log.exists, started.append)
    assert not started


def test_process_isolation_opt_in(inputs):
    wrapper = inputs[0].parent / "bwrap"
    wrapper.write_text("#!/bin/sh\nexit 0\n")
    wrapper.chmod(0o700)
    normal = build_launch(*inputs, (NVIDIA,))
    isolated = build_launch(*inputs, (NVIDIA,), isolate_processes=True)
    assert isolated.command == (
        str(wrapper), "--unshare-pid", "--die-with-parent", "--dev-bind", "/", "/",
        "--proc", "/proc", "--", *normal.command,
    )
    assert isolated.environment == normal.environment
    assert wrapper not in dict(normal.identities)
    assert wrapper in dict(isolated.identities)


def test_process_isolation_missing_wrapper_fails(inputs, monkeypatch):
    monkeypatch.setattr("gameunfold.runners.launch.shutil.which",
                        lambda name: None if name == "bwrap" else str(inputs[0].parent / name))
    with pytest.raises(ValueError, match="requires Bubblewrap"):
        build_launch(*inputs, (NVIDIA,), isolate_processes=True)


def test_process_isolation_rejects_changed_wrapper(inputs, tmp_path):
    wrapper = inputs[0].parent / "bwrap"
    wrapper.write_text("#!/bin/sh\nexit 0\n")
    wrapper.chmod(0o700)
    plan = build_launch(*inputs, (NVIDIA,), isolate_processes=True)
    wrapper.write_text("#!/bin/sh\nexit 7\n")
    with pytest.raises(ValueError, match="Launch file changed"):
        execute(plan, tmp_path / "managed", tmp_path / "never.log", lambda: False, lambda _: None)


def test_process_isolation_not_available_for_winetricks(inputs, tmp_path):
    with pytest.raises(ValueError, match="ordinary EXE"):
        build_launch(*inputs, (NVIDIA,), persistent_prefix=tmp_path / "prefix",
                     winetricks=("corefonts",), isolate_processes=True)


def test_network_namespace_is_explicit(inputs):
    wrapper = inputs[0].parent / "bwrap"
    wrapper.write_text("#!/bin/sh\nexit 0\n")
    wrapper.chmod(0o700)
    normal = build_launch(*inputs, (NVIDIA,), isolate_processes=True)
    network = build_launch(*inputs, (NVIDIA,), isolate_processes=True, isolate_network=True)
    assert "--unshare-net" not in normal.command
    assert network.command == (*normal.command[:3], "--unshare-net", *normal.command[3:])
    assert network.environment == normal.environment


def test_network_namespace_requires_pid_namespace(inputs):
    with pytest.raises(ValueError, match="requires process isolation"):
        build_launch(*inputs, (NVIDIA,), isolate_network=True)


def test_readonly_host_requires_process_isolation(inputs):
    with pytest.raises(ValueError, match="requires process isolation"):
        build_launch(*inputs, (NVIDIA,), readonly_host=True)


def test_readonly_host_mounts_only_prefix_writable(inputs):
    wrapper = inputs[0].parent / "bwrap"
    wrapper.write_text("#!/bin/sh\nexit 0\n")
    wrapper.chmod(0o700)
    plan = build_launch(*inputs, (NVIDIA,), isolate_processes=True, readonly_host=True)
    assert plan.readonly_host
    assert plan.command[:13] == (
        str(wrapper), "--unshare-pid", "--die-with-parent", "--ro-bind", "/", "/",
        "--dev-bind", "/dev", "/dev", "--proc", "/proc", "--bind", str(plan.prefix),
    )
    assert plan.command[13:15] == (str(plan.prefix), "--")


def test_readonly_host_rejects_broad_prefix(inputs):
    with pytest.raises(ValueError, match="Unsafe writable prefix"):
        build_launch(*inputs, (NVIDIA,), persistent_prefix=inputs[0].parent,
                     isolate_processes=True, readonly_host=True)


def test_readonly_host_rejects_external_recording(inputs, tmp_path):
    with pytest.raises(ValueError, match="does not support detailed logs"):
        build_launch(*inputs, (NVIDIA,), isolate_processes=True, readonly_host=True,
                     proton_log_dir=tmp_path / "logs")

def test_custom_environment_reaches_child_without_log_leak(inputs, tmp_path):
    secret = "winmm=n,b-private-value"
    plan = build_launch(
        *inputs, (NVIDIA,), persistent_prefix=tmp_path / "installed",
        environment_entries=(EnvironmentVariable("WINEDLLOVERRIDES", secret),),
        inherited={"PATH": "/bin", "GITHUB_TOKEN": "not-for-child"},
    )
    assert plan.environment["WINEDLLOVERRIDES"] == secret
    assert "GITHUB_TOKEN" not in plan.environment
    probe = (
        "import os, pathlib; "
        f"pathlib.Path({str(tmp_path / 'observed')!r}).write_text("
        "os.getenv('WINEDLLOVERRIDES', '') + '\\n' + "
        "str('GITHUB_TOKEN' in os.environ)); print(os.environ['WINEDLLOVERRIDES'])"
    )
    plan = replace(plan, command=(sys.executable, "-c", probe))
    log = tmp_path / "child.log"
    assert execute(plan, tmp_path / "managed", log, lambda: False, lambda _: None) == 0
    assert (tmp_path / "observed").read_text() == secret + "\nFalse"
    assert secret not in log.read_text()
    assert "[redacted]" in log.read_text()


@pytest.mark.parametrize("mode", ["unmanaged", "winetricks", "msi"])
def test_custom_environment_never_reaches_helpers(inputs, tmp_path, mode):
    kwargs = {"persistent_prefix": tmp_path / "installed"}
    if mode == "unmanaged":
        kwargs = {}
    elif mode == "winetricks":
        kwargs["winetricks"] = ("corefonts",)
    else:
        inputs[0].with_suffix(".msi").write_bytes(bytes.fromhex("d0cf11e0a1b11ae1"))
        kwargs["installer_msi"] = True
    executable = inputs[0].with_suffix(".msi") if mode == "msi" else inputs[0]
    with pytest.raises(ValueError, match="persistent game launch"):
        build_launch(executable, *inputs[1:], (NVIDIA,), **kwargs,
                     environment_entries=(EnvironmentVariable("DXVK_HUD", "fps"),))


def test_custom_environment_survives_bubblewrap_plan(inputs, tmp_path):
    wrapper = inputs[0].parent / "bwrap"
    wrapper.write_text("#!/bin/sh\nexit 0\n")
    wrapper.chmod(0o700)
    entries = (EnvironmentVariable("DXVK_HUD", "fps"),)
    normal = build_launch(*inputs, (NVIDIA,), persistent_prefix=tmp_path / "installed",
                          environment_entries=entries)
    isolated = build_launch(*inputs, (NVIDIA,), persistent_prefix=tmp_path / "installed",
                            environment_entries=entries, isolate_processes=True)
    assert isolated.environment == normal.environment
    assert isolated.environment["DXVK_HUD"] == "fps"
    assert isolated.command[-len(normal.command):] == normal.command


def test_output_redactor_handles_split_and_overlapping_values():
    redactor = OutputRedactor(("private", "private-long", "", "other"))
    parts = [redactor.feed(chunk) for chunk in (b"before pri", b"vate-lo", b"ng and ot", b"her after")]
    parts.append(redactor.feed(b"", final=True))
    assert b"".join(parts) == b"before [redacted] and [redacted] after"


def test_custom_environment_rejects_unfiltered_proton_logs(inputs, tmp_path):
    with pytest.raises(ValueError, match="Detailed Proton logging"):
        build_launch(*inputs, (NVIDIA,), persistent_prefix=tmp_path / "installed",
                     proton_log_dir=tmp_path / "logs",
                     environment_entries=(EnvironmentVariable("DXVK_HUD", "fps"),))
