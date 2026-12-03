"""Adapt only the staged Flatpak project's dependency metadata."""
import runpy
from pathlib import Path


def main():
    root = Path.cwd()
    helper = runpy.run_path(str(root / "packaging/qt-audit/prepare-native-project.py"))
    helper["prepare"](root)


if __name__ == "__main__":
    main()
