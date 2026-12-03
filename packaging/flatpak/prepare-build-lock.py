"""Combine reviewed build-tool pins with existing validated wheel discovery."""
import json
import runpy
import sys
from pathlib import Path


def main():
    directory = Path(__file__).resolve().parent
    api = runpy.run_path(str(directory / "prepare-wheels.py"))
    pins = api["PINS"]
    reviewed = json.loads((directory / "build-tools-lock.json").read_text())
    if set(reviewed) != {"setuptools", "wheel"} or not reviewed.keys() <= pins.keys():
        raise ValueError("Unexpected reviewed build-tool entries")
    cache = Path(sys.argv[1])
    result = {}
    for name, version in pins.items():
        if name in reviewed:
            entry = api["wheel_entry"]({
                "info": {"name": name, "version": version},
                "urls": [reviewed[name]],
            }, name, version)
            print(f"Using reviewed PyPI file and SHA256: {entry['filename']}", flush=True)
        else:
            entry = api["cached_entry"](cache, name, version)
        result[name] = entry
    Path(sys.argv[2]).write_text(json.dumps(result, indent=2) + "\n")


if __name__ == "__main__":
    main()
