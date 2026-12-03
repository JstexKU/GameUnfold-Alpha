"""Structured opt-in MangoHud settings and read-only GameMode diagnostics."""
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path

from gameunfold.runners.gamemode_diagnostics import host_status

POSITIONS = ("top-left", "top-right", "bottom-left", "bottom-right")
METRICS = (
    "fps", "frametime", "frame_timing", "cpu_stats", "cpu_temp", "cpu_power",
    "gpu_stats", "gpu_temp", "gpu_power", "ram", "vram", "gamemode",
)


@dataclass(frozen=True)
class Overlay:
    enabled: bool = False
    position: str = "top-left"
    font_size: int = 24
    metrics: tuple[str, ...] = ("fps", "frametime", "cpu_stats", "gpu_stats", "ram", "vram")
    record: bool = False

    def __post_init__(self):
        if type(self.enabled) is not bool or type(self.record) is not bool:
            raise ValueError("Invalid overlay flags")
        if self.position not in POSITIONS or type(self.font_size) is not int:
            raise ValueError("Invalid overlay layout")
        if not 12 <= self.font_size <= 48:
            raise ValueError("Overlay font size must be 12–48")
        if (
            not isinstance(self.metrics, tuple) or len(self.metrics) > len(METRICS)
            or any(m not in METRICS for m in self.metrics)
            or len(set(self.metrics)) != len(self.metrics)
        ):
            raise ValueError("Invalid overlay metrics")
        if self.record and not self.enabled:
            raise ValueError("Enable custom overlay before recording")

    def signature(self, effective):
        base = effective.signature
        if not effective.mangohud:
            return base
        if not self.enabled:
            return f"{base}|overlay:basic-v1" if effective.show_hud else base
        return (
            f"{base}|overlay:{self.position}:{self.font_size}:"
            f"{'+'.join(sorted(self.metrics))}:record:{int(self.record)}"
        )


def configuration(overlay, fps, visible, output=None):
    if not overlay.enabled:
        raise ValueError("Custom overlay not enabled")
    if fps is not None and (type(fps) is not int or not 20 <= fps <= 360):
        raise ValueError("Invalid FPS limiter configuration")
    # Whitelisted keys only; do not import user configuration files or upload logs.
    options = [f"{metric}={int(metric in overlay.metrics)}" for metric in METRICS]
    options.extend((
        f"position={overlay.position}", f"font_size={overlay.font_size}",
        f"no_display={int(not visible)}", "permit_upload=0", "upload_logs=0",
    ))
    if fps is not None:
        options.append(f"fps_limit={fps}")
    if overlay.record:
        if not visible:
            raise ValueError("Recording requires a visible MangoHud overlay")
        if output is None:
            raise ValueError("Recording directory is required")
        output = str(Path(output))
        if not Path(output).is_absolute() or any(c in output for c in ",:\\\r\n\x00"):
            raise ValueError("Recording directory contains unsupported characters")
        options.extend((
            f"output_folder={output}", "autostart_log=1", "log_interval=100",
            "log_duration=120",
        ))
    elif output is not None:
        raise ValueError("Unexpected recording directory")
    return ",".join(options)


def tool_status(which=None, run=None):
    """Read-only global status; neither tests nor requests GameMode optimizations."""
    which = which or shutil.which
    run = run or subprocess.run
    result = {name: bool(which(name)) for name in ("mangohud", "gamemoderun", "gamemoded")}
    result.update(status="unavailable", detail="", host={"scope": "unchecked"})
    daemon = which("gamemoded")
    if daemon:
        result["host"] = host_status()
        try:
            response = run(
                [daemon, "-s"], capture_output=True, text=True, errors="replace",
                timeout=3, check=False,
            )
            result["status"] = "queried" if response.returncode == 0 else "query_failed"
            result["detail"] = (response.stdout + "\n" + response.stderr).strip()[:2048]
        except (OSError, subprocess.TimeoutExpired) as error:
            result["status"] = "query_failed"
            result["detail"] = str(error)[:2048]
    return result
