"""Discover Proton installations without executing their contents."""
import os
import re
from dataclasses import dataclass
from pathlib import Path

from gameunfold.storage.paths import Paths


@dataclass(frozen=True)
class Proton:
    name: str
    path: Path
    source: str


def valid_proton(path: Path) -> bool:
    executable = path / "proton"
    return (
        executable.is_file() and os.access(executable, os.X_OK)
        and (path / "files" / "bin" / "wine").is_file()
    )


def managed_root() -> Path:
    return Paths.discover().data / "runners" / "proton"


def steam_libraries(root: Path) -> tuple[Path, ...]:
    """Read library path fields from Steam's current libraryfolders.vdf."""
    try:
        text = (root / "steamapps/libraryfolders.vdf").read_text(errors="replace")
    except OSError:
        return ()
    result = []
    for value in re.findall(r'(?m)^\s*"path"\s*"((?:\\.|[^"\\])*)"', text):
        value = value.replace(r"\\", "\\").replace(r'\"', '"')
        path = Path(value)
        if path.is_absolute():
            result.append(path)
    return tuple(result)


def discover(
    root: Path, custom: tuple[Path, ...] = (), home: Path | None = None,
    *, system_roots: tuple[Path, ...] | None = None,
) -> list[Proton]:
    home = Path.home() if home is None else home
    roots = [(root, "managed")]
    if system_roots is None:
        system_roots = (Path("/usr/share/steam/compatibilitytools.d"),
                        Path("/usr/local/share/steam/compatibilitytools.d"))
    roots.extend((folder, "system") for folder in system_roots)
    steam_roots = (
        home / ".steam/steam", home / ".local/share/Steam",
        home / ".steam/debian-installation",
        home / ".var/app/com.valvesoftware.Steam/data/Steam",
    )
    for steam in steam_roots:
        roots.append((steam / "compatibilitytools.d", "steam-custom"))
        roots.append((steam / "steamapps/common", "steam"))
        roots.extend((p / "steamapps/common", "steam") for p in steam_libraries(steam))
    roots.extend((p, "custom") for p in custom)
    found = {}
    for folder, source in roots:
        try:
            candidates = [folder] if valid_proton(folder) else sorted(folder.iterdir())
        except OSError:
            continue
        for path in candidates:
            try:
                if path.name.startswith(".") or not valid_proton(path):
                    continue
                if source == "managed" and path.is_symlink():
                    continue
                resolved = path.resolve()
            except (OSError, RuntimeError):
                continue
            if resolved not in found:
                found[resolved] = Proton(path.name, resolved, source)
    return sorted(found.values(), key=lambda item: (item.name.casefold(), str(item.path)))
