"""Read-only installation prerequisites; no package or prefix modifications."""
import os
import shutil
from dataclasses import dataclass
from pathlib import Path

from gameunfold.graphics.selection import plan_gpu
from gameunfold.hardware.diagnostics import libraries_32
from gameunfold.library.local import parse_arguments, validate_exe
from gameunfold.runners.prefix import Prefix
from gameunfold.runners.profiles import resolve
from gameunfold.runners.proton import valid_proton
from gameunfold.runners.umu import resolve_umu


@dataclass(frozen=True)
class Check:
    key: str
    status: str
    detail: str = ""


def installation_checks(runner, destination, gpus, preference, *, source_bytes=0):
    destination = Path(destination)
    plan = plan_gpu(tuple(gpus), preference)
    checks = [
        Check("umu", "ok" if resolve_umu() else "blocked"),
        Check("proton", "ok" if valid_proton(Path(runner)) else "blocked"),
        Check("gpu", "blocked" if plan.method == "blocked" else
              "warning" if plan.method == "system" else "ok", plan.reason),
    ]
    try:
        if not destination.is_dir() or not os.access(destination, os.W_OK | os.X_OK):
            checks.append(Check("storage", "blocked"))
        else:
            free = shutil.disk_usage(destination).free
            checks.append(Check("storage", "blocked" if free == 0 else
                                "warning" if free < max(source_bytes, 2 * 1024**3) else "ok",
                                f"{free / 1024**3:.2f} GiB free"))
    except OSError:
        checks.append(Check("storage", "blocked"))
    checks.extend((
        Check("vulkan", "warning", "Probe available; runtime not tested" if shutil.which("vulkaninfo")
              else "Diagnostic tool unavailable; Vulkan status unknown"),
        Check("lib32", "warning", "Host libraries detected: " + ", ".join(libraries_32(tuple(map(
            Path, ("/usr/lib32", "/usr/lib/i386-linux-gnu", "/lib/i386-linux-gnu", "/usr/lib", "/lib"),
        )))) + "; runtime compatibility not verified"),
        Check("winetricks", "ok" if shutil.which("winetricks") else "warning"),
        Check("dependencies", "warning", "Game-specific dependencies not established"),
    ))
    return tuple(checks)


def game_checks(game, runner, root, gpus, preference, profile):
    """Explicit read-only preview, never an authorization to launch."""
    checks = []
    try:
        if not game.executable:
            raise ValueError("Missing executable")
        validate_exe(Path(game.executable))
    except (OSError, ValueError, RuntimeError) as error:
        checks.append(Check("exe", "blocked", str(error)))
    else:
        checks.append(Check("exe", "ok"))
    checks.extend((
        Check("umu", "ok" if resolve_umu() else "blocked"),
        Check("proton", "ok" if runner and valid_proton(Path(runner)) else "blocked"),
    ))
    gpu = plan_gpu(tuple(gpus), game.gpu or preference)
    checks.append(Check("gpu", "blocked" if gpu.method == "blocked" else
                        "warning" if gpu.method == "system" else "ok", gpu.reason))
    try:
        parse_arguments(game.arguments)
    except ValueError as error:
        checks.append(Check("arguments", "blocked", str(error)))
    else:
        checks.append(Check("arguments", "ok"))
    try:
        resolve(profile, game, gpu.gpu)
    except ValueError as error:
        checks.append(Check("profile", "blocked", str(error)))
    else:
        checks.append(Check("profile", "ok"))
    try:
        location = Path(game.prefix_root) if game.prefix_root else Path(root)
        if game.prefix_root and not location.is_dir():
            raise ValueError("Selected prefix storage is unavailable")
        manager = Prefix(location, game.prefix_key)
        manager.check()
        if manager.pending_restore() is not None:
            checks.append(Check("prefix", "warning", "Interrupted restore requires review"))
        elif not manager.path.is_dir():
            checks.append(Check("prefix", "warning", "First launch creates a prefix"))
        elif not manager.last_runner():
            checks.append(Check("prefix", "warning", "Runner marker missing"))
        elif runner and manager.last_runner() != str(Path(runner).resolve()):
            checks.append(Check("prefix", "warning", "Runner change may require backup"))
        else:
            checks.append(Check("prefix", "ok"))
    except (OSError, ValueError, RuntimeError) as error:
        checks.append(Check("prefix", "blocked", str(error)))
    return tuple(checks)
