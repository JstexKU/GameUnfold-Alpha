import os
from dataclasses import dataclass
from pathlib import Path


def xdg(variable: str, fallback: Path) -> Path:
    value = Path(os.environ.get(variable, ""))
    return value if value.is_absolute() else fallback


@dataclass(frozen=True)
class Paths:
    config: Path
    data: Path
    cache: Path
    state: Path

    @classmethod
    def discover(cls):
        home = Path.home()
        return cls(
            xdg("XDG_CONFIG_HOME", home / ".config") / "gameunfold",
            xdg("XDG_DATA_HOME", home / ".local/share") / "gameunfold",
            xdg("XDG_CACHE_HOME", home / ".cache") / "gameunfold",
            xdg("XDG_STATE_HOME", home / ".local/state") / "gameunfold",
        )

    def prepare(self):
        for path in (self.config, self.data, self.cache, self.state):
            path.mkdir(parents=True, exist_ok=True)
