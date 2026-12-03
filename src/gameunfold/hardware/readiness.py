"""Read-only feature prerequisites, distinct from game compatibility checks."""
import ctypes
import shutil
from dataclasses import dataclass

from gameunfold.downloads.engine import binding
from gameunfold.downloads.extract import library as archive_library
from gameunfold.runners.umu import resolve_umu


@dataclass(frozen=True)
class FeatureCheck:
    key: str
    status: str
    detail: str = ""


def tool(key, executable):
    path = shutil.which(executable)
    return FeatureCheck(key, "found" if path else "missing", path or "")


def probe(key, load):
    try:
        detail = load()
    except ImportError as error:
        # An absent top-level module differs from a broken native import.
        status = "missing" if isinstance(error, ModuleNotFoundError) and error.name == "libtorrent" else "error"
        return FeatureCheck(key, status, str(error))
    except (OSError, RuntimeError, AttributeError, ValueError) as error:
        return FeatureCheck(key, "error", str(error))
    return FeatureCheck(key, "found", str(detail))


def torrent_version():
    module = binding()
    return getattr(module, "__version__", None) or getattr(module, "version", None)


def archive_version():
    lib = archive_library()
    return lib._name


def controller_library():
    # Load and check the API without initializing SDL, enumerating or grabbing devices.
    lib = ctypes.CDLL("libSDL2-2.0.so.0")
    for symbol in ("SDL_InitSubSystem", "SDL_GameControllerOpen", "SDL_GameControllerGetButton"):
        getattr(lib, symbol)
    return "SDL2"


def discover_readiness():
    umu = resolve_umu()
    return (
        FeatureCheck("umu", "found" if umu else "missing", umu or ""),
        probe("torrent", torrent_version),
        probe("archive", archive_version),
        tool("gamemode", "gamemoderun"),
        tool("mangohud", "mangohud"),
        tool("isolation", "bwrap"),
        probe("controller", controller_library),
    )
