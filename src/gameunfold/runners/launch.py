"""Explicit local executable launch via UMU; no shell or system modifications."""
import os
import re
import select
import shutil
import signal
import stat
import subprocess
import time
from dataclasses import dataclass
from pathlib import Path

from gameunfold.graphics.selection import plan_gpu
from gameunfold.hardware.probe import GPU
from gameunfold.hardware.sandbox import is_flatpak
from gameunfold.library.environment import launch_environment
from gameunfold.runners.dependencies import VERBS
from gameunfold.runners.overlay import Overlay, configuration
from gameunfold.runners.prefix import legacy_path, safe_directory
from gameunfold.runners.proton import valid_proton
from gameunfold.runners.releases import managed_lock
from gameunfold.runners.runtime import launch_options
from gameunfold.runners.umu import resolve_umu

WINETRICKS_VERBS = VERBS
MAX_LOG_BYTES = 64 * 1024**2
LOG_FOOTER_RESERVE = 256
TERMINATION_GRACE = 5.0
LOG_TRUNCATED = b"\n[GameUnfold: launch output truncated]\n"

# Explicit compatibility environment, not a security sandbox.
ENV_KEYS = frozenset({
    "HOME", "USER", "LOGNAME", "LANG", "LANGUAGE", "TZ", "PATH",
    "DISPLAY", "WAYLAND_DISPLAY", "XAUTHORITY", "XDG_RUNTIME_DIR",
    "XDG_CONFIG_HOME", "XDG_DATA_HOME", "XDG_CACHE_HOME", "XDG_STATE_HOME",
    "XDG_DATA_DIRS", "XDG_CONFIG_DIRS", "XDG_SESSION_TYPE", "XDG_CURRENT_DESKTOP",
    "DBUS_SESSION_BUS_ADDRESS", "PULSE_SERVER", "PIPEWIRE_REMOTE",
    "SDL_AUDIODRIVER", "SDL_VIDEODRIVER", "QT_QPA_PLATFORM",
    "DRI_PRIME", "__NV_PRIME_RENDER_OFFLOAD", "__NV_PRIME_RENDER_OFFLOAD_PROVIDER",
    "__GLX_VENDOR_LIBRARY_NAME", "__VK_LAYER_NV_optimus",
    "MESA_VK_DEVICE_SELECT", "MESA_VK_DEVICE_SELECT_FORCE_DEFAULT_DEVICE",
})
LOCALE_KEYS = frozenset({
    "LC_ALL", "LC_ADDRESS", "LC_COLLATE", "LC_CTYPE", "LC_IDENTIFICATION",
    "LC_MEASUREMENT", "LC_MESSAGES", "LC_MONETARY", "LC_NAME", "LC_NUMERIC",
    "LC_PAPER", "LC_TELEPHONE", "LC_TIME",
})


def inherited_environment(original):
    env = {key: value for key, value in original.items()
           if key in ENV_KEYS or key in LOCALE_KEYS}
    entries = [entry for entry in env.get("PATH", os.defpath).split(os.pathsep)
               if Path(entry).is_absolute()]
    env["PATH"] = os.pathsep.join(entries) or os.defpath
    return env


def file_identity(path):
    info = path.stat()
    if not stat.S_ISREG(info.st_mode):
        raise ValueError(f"Not a regular executable: {path}")
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns


@dataclass(frozen=True)
class Launch:
    command: tuple[str, ...]
    environment: dict[str, str]
    cwd: Path
    prefix: Path
    runner: Path
    gpu_name: str
    gpu_pci: str | None = None
    identities: tuple[tuple[Path, tuple[int, ...]], ...] = ()
    readonly_host: bool = False
    private_values: tuple[str, ...] = ()


def build_launch(
    executable: Path, runner: Path, prefix_root: Path, gpus: tuple[GPU, ...],
    preference: str = "auto", *, gamemode=False, mangohud=False,
    inherited: dict[str, str] | None = None,
    persistent_prefix: Path | None = None,
    winetricks: tuple[str, ...] = (),
    arguments: tuple[str, ...] = (),
    proton_log_dir: Path | None = None,
    installer_msi: bool = False,
    fps_limit: int | None = None,
    show_hud: bool = True,
    overlay=None,
    overlay_output: Path | None = None,
    isolate_processes: bool = False,
    isolate_network: bool = False,
    readonly_host: bool = False,
    environment_entries=(),
) -> Launch:
    executable = executable.resolve(strict=True)
    runner = runner.resolve(strict=True)
    suffix = ".msi" if installer_msi else ".exe"
    if executable.suffix.lower() != suffix or not executable.is_file():
        raise ValueError(f"Choose a local Windows {suffix.upper()} file")
    with executable.open("rb") as handle:
        expected = bytes.fromhex("d0cf11e0a1b11ae1") if installer_msi else b"MZ"
        if handle.read(len(expected)) != expected:
            raise ValueError("File does not have the expected Windows signature")
    custom_environment = launch_environment(environment_entries)
    if custom_environment and proton_log_dir is not None:
        raise ValueError("Detailed Proton logging is unavailable with custom environment")
    if custom_environment and (installer_msi or winetricks or persistent_prefix is None):
        raise ValueError("Custom environment requires a persistent game launch")
    if installer_msi and (
        persistent_prefix is None or winetricks or gamemode or mangohud or arguments
    ):
        raise ValueError("MSI requires a dedicated prefix and interactive installation")
    if isolate_network and not isolate_processes:
        raise ValueError("Network isolation requires process isolation")
    if readonly_host and not isolate_processes:
        raise ValueError("Read-only host mode requires process isolation")
    if readonly_host and (proton_log_dir is not None or overlay_output is not None):
        raise ValueError("Read-only host mode does not support detailed logs or overlay recording")
    if isolate_processes and (installer_msi or winetricks):
        raise ValueError("Process isolation is only available for ordinary EXE launches")
    if not valid_proton(runner):
        raise ValueError("Selected Proton installation is unavailable")
    umu = resolve_umu()
    if not umu or not Path(umu).is_absolute():
        if is_flatpak():
            raise ValueError("umu-run unavailable inside Flatpak; use the native package or AppImage")
        raise ValueError("Selected umu-run unavailable; review UMU Launcher in Proton manager")
    tools = [Path(umu)]
    plan = plan_gpu(gpus, preference)
    if plan.method == "blocked":
        raise ValueError(f"GPU selection blocked: {plan.reason}")
    original = dict(os.environ if inherited is None else inherited)
    env = plan.launch_environment(inherited_environment(original))
    prefix = persistent_prefix or legacy_path(prefix_root.resolve(), executable, runner)
    if prefix.is_symlink():
        raise ValueError("Unexpected prefix symlink")
    if readonly_host:
        validate_writable_prefix(prefix, runner)
    env.update({
        "WINEPREFIX": str(prefix), "PROTONPATH": str(runner),
        "GAMEID": "umu-default", "PROTON_VERB": "waitforexitandrun",
    })
    env.update(launch_options())
    env.update(custom_environment)
    if proton_log_dir is not None:
        env["PROTON_LOG"] = "1"
        env["PROTON_LOG_DIR"] = str(proton_log_dir.absolute())
    if any("\x00" in argument for argument in arguments):
        raise ValueError("Invalid launch argument")
    if winetricks:
        if arguments:
            raise ValueError("Game arguments are not supported for Winetricks")
        if (persistent_prefix is None or len(winetricks) != len(set(winetricks))
                or any(v not in WINETRICKS_VERBS for v in winetricks)):
            raise ValueError("Unsupported Winetricks operation")
        if gamemode or mangohud:
            raise ValueError("Disable wrappers for Winetricks")
        command = [umu, "winetricks", *winetricks]
    elif installer_msi:
        windows_path = "Z:" + str(executable).replace("/", "\\")
        command = [umu, r"C:\windows\system32\msiexec.exe", "/i", windows_path]
        env["STEAM_COMPAT_INSTALL_PATH"] = str(executable.parent)
    else:
        command = [umu, str(executable), *arguments]
    if fps_limit is not None:
        if (
            type(fps_limit) is not int or not 20 <= fps_limit <= 360
            or not mangohud or winetricks or installer_msi
        ):
            raise ValueError("Invalid FPS limiter configuration")
        env.pop("MANGOHUD_FPS_LIMIT", None)
        env.pop("MANGOHUD_CONFIGFILE", None)
        env["MANGOHUD_CONFIG"] = f"fps_limit={fps_limit},no_display={int(not show_hud)}"
    if overlay is not None and overlay.enabled:
        if not mangohud or winetricks or installer_msi:
            raise ValueError("Custom overlay requires a game launch with MangoHud")
        env.pop("MANGOHUD_FPS_LIMIT", None)
        env.pop("MANGOHUD_CONFIGFILE", None)
        env["MANGOHUD_CONFIG"] = configuration(overlay, fps_limit, show_hud, overlay_output)
    elif overlay_output is not None:
        raise ValueError("Unexpected overlay recording directory")
    elif mangohud and show_hud:
        # A visible HUD has explicit defaults, independent of global/per-game files.
        # Keep the separate hidden limiter behavior and custom settings unchanged.
        env["MANGOHUD_CONFIG"] = configuration(Overlay(enabled=True), fps_limit, True)
    if gamemode:
        wrapper = shutil.which("gamemoderun")
        if not wrapper or not Path(wrapper).is_absolute():
            raise ValueError("gamemoderun not found")
        tools.append(Path(wrapper))
        command.insert(0, wrapper)
    if mangohud:
        hud = shutil.which("mangohud")
        if not hud or not Path(hud).is_absolute():
            raise ValueError("MangoHud not found")
        tools.append(Path(hud))
        env["MANGOHUD"] = "1"
    if isolate_processes:
        wrapper = shutil.which("bwrap")
        if not wrapper or not Path(wrapper).is_absolute():
            raise ValueError("Process isolation requires Bubblewrap (bwrap)")
        tools.append(Path(wrapper))
        # Retain host mounts and devices. Unix sockets and host services remain
        # accessible, even when direct IP networking is isolated.
        options = [wrapper, "--unshare-pid", "--die-with-parent"]
        if isolate_network:
            options.append("--unshare-net")
        if readonly_host:
            options.extend(("--ro-bind", "/", "/", "--dev-bind", "/dev", "/dev",
                            "--proc", "/proc", "--bind", str(prefix), str(prefix)))
        else:
            options.extend(("--dev-bind", "/", "/", "--proc", "/proc"))
        command = [*options, "--", *command]
    for tool in tools:
        if not tool.is_file() or not os.access(tool, os.X_OK):
            raise ValueError(f"Launch tool unavailable: {tool}")
    identities = tuple(
        (path, file_identity(path))
        for path in (executable, runner / "proton", runner / "files/bin/wine", *tools)
    )
    return Launch(tuple(command), env, executable.parent, prefix, runner,
                  plan.gpu.name if plan.gpu else "System default",
                  plan.gpu.pci if plan.gpu else None, identities, readonly_host,
                  tuple(custom_environment.values()))


def validate_writable_prefix(prefix, runner):
    if not prefix.is_absolute() or prefix.resolve() != prefix:
        raise ValueError("Read-only host mode requires a canonical prefix path")
    if (Path.home().resolve().is_relative_to(prefix) or runner.is_relative_to(prefix)
            or prefix.is_relative_to(runner)
            or any(prefix.is_relative_to(Path(root)) for root in
                   ("/dev", "/proc", "/sys", "/run", "/etc", "/usr"))):
        raise ValueError("Unsafe writable prefix for read-only host mode")
    safe_directory(prefix)


def verify_launch_files(launch):
    for path, expected in launch.identities:
        try:
            actual = file_identity(path)
        except OSError as error:
            raise ValueError(f"Launch file changed; review and start again: {path}") from error
        if actual != expected:
            raise ValueError(f"Launch file changed; review and start again: {path}")


def signal_group(process, sig):
    try:
        os.killpg(process.pid, sig)
    except ProcessLookupError:
        pass


class OutputRedactor:
    """Redact exact nonempty values across arbitrary read boundaries."""

    def __init__(self, values):
        encoded = sorted({os.fsencode(value) for value in values if value},
                         key=lambda value: (-len(value), value))
        self.pattern = re.compile(b"|".join(map(re.escape, encoded))) if encoded else None
        self.overlap = max(map(len, encoded), default=1) - 1
        self.pending = b""

    def feed(self, data, *, final=False):
        if self.pattern is None:
            return data
        data = self.pending + data
        limit = len(data) if final else max(0, len(data) - self.overlap)
        result = bytearray()
        cursor = 0
        for match in self.pattern.finditer(data):
            if match.start() >= limit:
                break
            result.extend(data[cursor:match.start()])
            result.extend(b"[redacted]")
            cursor = match.end()
        boundary = max(cursor, limit)
        result.extend(data[cursor:boundary])
        self.pending = data[boundary:]
        return bytes(result)


class BoundedLog:
    """Keep draining output after the storage budget is exhausted."""

    def __init__(self, output, private_values=()):
        self.output = output
        self.redactor = OutputRedactor(private_values)
        self.remaining = max(0, MAX_LOG_BYTES - LOG_FOOTER_RESERVE)
        self.truncated = False
        self.failed = False

    def write(self, data):
        keep = min(len(data), self.remaining)
        if keep < len(data):
            self.truncated = True
        if self.failed or not keep:
            return
        try:
            self.output.write(data[:keep])
            self.remaining -= keep
        except OSError:
            self.failed = True

    def drain(self, fd, timeout):
        # Bound work per iteration so cancellation is checked under continuous output.
        if not select.select([fd], [], [], timeout)[0]:
            return True
        for _ in range(16):
            try:
                block = os.read(fd, 65536)
            except BlockingIOError:
                return True
            if not block:
                return False
            self.write(self.redactor.feed(block))
        return True

    def finish(self, code):
        self.write(self.redactor.feed(b"", final=True))
        if self.failed:
            return
        try:
            if self.truncated:
                self.output.write(LOG_TRUNCATED)
            self.output.write(f"\nUMU exit code: {code}\n".encode())
        except OSError:
            self.failed = True


def execute(launch: Launch, root: Path, log: Path, cancelled, started, prepare=None, after=None) -> int:
    """Hold the manager lock during the supervised process; never reuse Steam prefixes."""
    with managed_lock(root):
        if not valid_proton(launch.runner):
            raise ValueError("Selected Proton installation disappeared")
        if cancelled():
            raise InterruptedError("Launch cancelled")
        verify_launch_files(launch)
        if prepare is not None:
            prepare()
        if cancelled():
            raise InterruptedError("Launch cancelled")
        verify_launch_files(launch)
        launch.prefix.mkdir(parents=True, exist_ok=True, mode=0o700)
        if launch.prefix.is_symlink() or not launch.prefix.is_dir():
            raise ValueError("Invalid prefix directory")
        if launch.readonly_host:
            validate_writable_prefix(launch.prefix, launch.runner)
        log.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        safe_directory(log.parent)
        directory = os.open(log.parent, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            fd = os.open(log.name, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW,
                         0o600, dir_fd=directory)
        finally:
            os.close(directory)
        with os.fdopen(fd, "wb", buffering=0) as output:
            bounded = BoundedLog(output, launch.private_values)
            bounded.write(f"Runner: {launch.runner}\nPrefix: {launch.prefix}\n".encode())
            bounded.write(f"GPU: {launch.gpu_name}\n".encode())
            bounded.write(f"Command: {launch.command[0]!r} (arguments omitted)\n\n".encode())
            verify_launch_files(launch)
            if launch.readonly_host:
                validate_writable_prefix(launch.prefix, launch.runner)
            if cancelled():
                raise InterruptedError("Launch cancelled")
            process = subprocess.Popen(
                launch.command, cwd=launch.cwd, env=launch.environment,
                stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                start_new_session=True,
            )
            try:
                assert process.stdout is not None
                pipe = process.stdout.fileno()
                os.set_blocking(pipe, False)
                reading = True
                started(process.pid)
                deadline = None
                # Keep the leader unreaped during cancellation. Its PID remains
                # reserved while we signal its original process group.
                while True:
                    if deadline is None:
                        if cancelled():
                            signal_group(process, signal.SIGTERM)
                            deadline = time.monotonic() + TERMINATION_GRACE
                        elif process.poll() is not None:
                            break
                    elif time.monotonic() >= deadline:
                        signal_group(process, signal.SIGKILL)
                        break
                    if reading:
                        reading = bounded.drain(pipe, 0.1)
                    else:
                        time.sleep(0.1)
                code = process.wait()
                # Drain buffered output, but never wait indefinitely for descendants
                # that inherited the pipe and outlived the supervised process.
                drain_deadline = time.monotonic() + 0.5
                while reading and time.monotonic() < drain_deadline:
                    reading = bounded.drain(pipe, 0.01)
                if reading:
                    bounded.truncated = True
                bounded.finish(code)
                if after is not None:
                    # A dead supervised process is not proof that all Wine writers exited.
                    # Only invoke the callback for a normal successful exit and empty process group.
                    quiet = False
                    if code == 0 and not cancelled() and deadline is None:
                        try:
                            os.killpg(process.pid, 0)
                        except ProcessLookupError:
                            quiet = True
                        except PermissionError:
                            pass
                    after(quiet)
                return code
            finally:
                try:
                    if process.returncode is None:
                        signal_group(process, signal.SIGKILL)
                        process.wait()
                finally:
                    if process.stdout is not None:
                        process.stdout.close()
