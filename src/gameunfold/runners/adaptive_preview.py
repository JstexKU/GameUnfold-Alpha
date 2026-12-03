"""Read-only validation of a repeated recommendation against the current machine."""
from dataclasses import dataclass, replace
from pathlib import Path

from gameunfold.graphics.selection import plan_gpu
from gameunfold.hardware.probe import discover as discover_hardware
from gameunfold.library.local import parse_arguments
from gameunfold.runners.adaptive_series import identity
from gameunfold.runners.fingerprint import capture
from gameunfold.runners.profiles import Profile, resolve
from gameunfold.runners.proton import valid_proton


@dataclass(frozen=True)
class Preview:
    reason: str
    changes: tuple = ()


def configuration(game, runner, profile, overlay, hardware, preference, cancelled):
    if cancelled():
        raise InterruptedError("Preview cancelled")
    if not game.executable or not runner:
        raise ValueError("Missing executable or runner")
    executable = Path(game.executable)
    runner = Path(runner)
    if not executable.is_absolute() or not runner.is_absolute():
        raise ValueError("Non-absolute launch paths")
    runner = runner.resolve(strict=True)
    if not valid_proton(runner) or not executable.is_file():
        raise ValueError("Missing launch files")
    gpu = plan_gpu(hardware.gpus, game.gpu or preference)
    if gpu.method == "blocked" or gpu.gpu is None:
        raise ValueError("GPU selection is not explicit")
    effective = resolve(profile, game, gpu.gpu)
    if not overlay.enabled or not overlay.record or not effective.show_hud:
        raise ValueError("Comparable recording configuration unavailable")
    evidence = capture(executable, runner, gpu.gpu.driver, cancelled)
    if cancelled():
        raise InterruptedError("Preview cancelled")
    return {
        **evidence, "launch_files_stable": True,
        "runner": str(runner), "executable": game.executable,
        "gpu": gpu.gpu.pci, "gpu_name": gpu.gpu.name, "gpu_driver": gpu.gpu.driver,
        "cpu": hardware.cpu, "kernel": hardware.kernel,
        "arguments": list(parse_arguments(game.arguments)), "gamemode": effective.gamemode,
        "mangohud": effective.mangohud, "profile": profile.mode,
        "effective_mode": effective.mode, "fps_limit": effective.fps,
        "signature": overlay.signature(effective),
    }


def preview(reference, series, game, default_runner, profile, overlay, preference,
            cancelled=lambda: False):
    """Only reproduce a tested configuration; never save it or launch anything."""
    if series.reason != "repeatable" or series.candidate not in ("A", "B"):
        return Preview("no_consensus")
    try:
        target = reference[series.candidate.lower()]["configuration"]
        baseline = reference["b" if series.candidate == "A" else "a"]["configuration"]
        hardware = discover_hardware()
        runner = game.runner or default_runner
        current = configuration(game, runner, profile, overlay, hardware, preference, cancelled)
        if identity(current) == identity(target):
            return Preview("already_current")
        if identity(current) != identity(baseline):
            return Preview("stale_baseline")
        proposed_game, proposed_profile, proposed_runner = game, profile, runner
        if series.setting == "runner":
            proposed_runner = target["runner"]
            changes = (("runner", str(Path(runner).resolve()), proposed_runner),)
        elif series.setting == "gamemode" and profile.mode == "custom":
            proposed_game = replace(game, gamemode=target["gamemode"])
            changes = (("gamemode", game.gamemode, proposed_game.gamemode),)
        elif series.setting == "profile":
            proposed_profile = Profile(target["profile"], target["fps_limit"])
            changes = (("profile", profile.mode, proposed_profile.mode),)
        else:
            return Preview("unsupported")
        candidate = configuration(proposed_game, proposed_runner, proposed_profile, overlay,
                                  hardware, preference, cancelled)
        if identity(candidate) != identity(target):
            return Preview("stale_candidate")
        return Preview("ready", changes)
    except InterruptedError:
        return Preview("cancelled")
    except (OSError, ValueError, RuntimeError, KeyError, TypeError, AttributeError):
        return Preview("unavailable")
