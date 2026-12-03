"""Per-game opt-in launch profiles; never alter the host or game files."""
import shutil
from dataclasses import dataclass

MODES = ("custom", "auto", "performance", "balanced", "powersave", "compatibility")


@dataclass(frozen=True)
class Profile:
    mode: str = "custom"
    fps: int | None = None

    def __post_init__(self):
        if self.mode not in MODES:
            raise ValueError("Unknown performance profile")
        if self.fps is not None and (
            self.mode != "custom" or type(self.fps) is not int or not 20 <= self.fps <= 360
        ):
            raise ValueError("Custom FPS limit must be between 20 and 360")


@dataclass(frozen=True)
class Effective:
    mode: str
    gamemode: bool
    mangohud: bool
    fps: int | None
    show_hud: bool

    @property
    def signature(self):
        # Older observations had only wrapper flags; preserve matching for uncapped launches.
        return "" if self.fps is None else f"mangohud-fps:{self.fps}:hud:{int(self.show_hud)}"


def resolve(profile, game, gpu, available=None):
    available = available or shutil.which
    mode = profile.mode
    if mode == "auto":
        kind = gpu.kind if gpu is not None else "unknown"
        mode = {"integrated": "powersave", "discrete": "balanced"}.get(kind, "compatibility")
    gamemode, hud, cap = {
        "custom": (game.gamemode, game.mangohud, profile.fps),
        "performance": (True, game.mangohud, None),
        "balanced": (False, game.mangohud, 60),
        "powersave": (False, game.mangohud, 30),
        "compatibility": (False, False, None),
    }[mode]
    mangohud = hud or cap is not None
    if gamemode and not available("gamemoderun"):
        raise ValueError("GameMode is required for the selected profile")
    if mangohud and not available("mangohud"):
        raise ValueError("MangoHud is required for the selected profile")
    return Effective(mode, gamemode, mangohud, cap, hud)
