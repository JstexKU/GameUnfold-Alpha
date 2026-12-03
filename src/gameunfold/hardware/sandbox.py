"""Identify the current Flatpak sandbox, not the host's installed packages."""
from pathlib import Path


def is_flatpak() -> bool:
    return Path("/.flatpak-info").is_file()
