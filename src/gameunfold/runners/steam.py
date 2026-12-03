"""Explicit Steam client dispatch; never run a game's executable directly."""
import os
import subprocess
from dataclasses import dataclass
from pathlib import Path

from gameunfold.hardware.sandbox import is_flatpak
from gameunfold.library.steam_records import revalidate
from gameunfold.runners.launch import file_identity, inherited_environment

STEAM = Path("/usr/bin/steam")
FLATPAK = Path("/usr/bin/flatpak")
FLATPAK_ID = "com.valvesoftware.Steam"


@dataclass(frozen=True)
class Client:
    kind: str
    executable: Path
    identity: tuple


def client_at(kind, path):
    try:
        if path.is_absolute() and os.access(path, os.X_OK):
            return Client(kind, path, file_identity(path))
    except (OSError, ValueError):
        pass
    return None


def clients():
    if is_flatpak():
        return ()  # Host Steam dispatch is not supported by the restricted manifest.
    result = []
    native = client_at("native", STEAM)
    if native:
        result.append(native)
    flatpak = client_at("flatpak", FLATPAK)
    if flatpak:
        try:
            probe = subprocess.run(
                [str(flatpak.executable), "info", FLATPAK_ID],
                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                env=inherited_environment(os.environ), timeout=5, check=False,
            )
            if probe.returncode == 0:
                result.append(flatpak)
        except (OSError, subprocess.TimeoutExpired):
            pass
    return tuple(result)


def command(client, app_id):
    if type(app_id) is not int or not 1 <= app_id <= 2**32 - 1:
        raise ValueError("Invalid Steam AppID")
    if client.kind == "native" and client.executable == STEAM:
        return (str(STEAM), "-applaunch", str(app_id))
    if client.kind == "flatpak" and client.executable == FLATPAK:
        return (str(FLATPAK), "run", FLATPAK_ID, "-applaunch", str(app_id))
    raise ValueError("Unsupported Steam client")


def dispatch(records, game, client, start):
    """Revalidate the reviewed record and client immediately before handoff."""
    if is_flatpak():
        raise ValueError("Host Steam dispatch is unavailable inside Flatpak")
    argv = command(client, game.app_id)
    if game not in records.list():
        raise ValueError("Steam reference changed; refresh the library")
    revalidate(game)
    if client_at(client.kind, client.executable) != client:
        raise ValueError("Steam client changed; review again")
    if not start(argv, inherited_environment(os.environ)):
        raise RuntimeError("Could not start the Steam client")
