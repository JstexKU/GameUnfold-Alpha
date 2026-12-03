"""Generate a wheel-only Flatpak module from pinned PyPI releases and digests."""
import json
import re
import shlex
import subprocess
import sys
import tempfile
from pathlib import Path

# 25.08 uses CPython 3.13; verify against the actual SDK before generating.
PINS = {
    "setuptools": "84.2.1",
    "wheel": "0.48.0",
    "shiboken6": "6.12.0",
    "PySide6-Essentials": "6.12.0",
    "libtorrent": "2.0.16",
}


def select(files):
    candidates = []
    for entry in files:
        name = entry["filename"]
        if entry.get("yanked") or not name.endswith(".whl"):
            continue
        tags = name[:-4].rsplit("-", 3)[-3:]
        python, abi, platform = tags
        pure_python = platform == "any" and abi == "none" and "py3" in python.split(".")
        native = "x86_64" in platform and "manylinux" in platform and (
            (python == "cp313" and abi == "cp313")
            or (python in ("cp39", "cp310", "cp311", "cp312", "cp313") and abi == "abi3")
        )
        if pure_python or native:
            candidates.append(entry)
    if len(candidates) != 1:
        raise RuntimeError(f"Expected one compatible wheel, found {[x['filename'] for x in candidates]}")
    return candidates[0]


def normalize(value):
    return re.sub(r"[-_.]+", "-", value).lower()


def wheel_entry(metadata, name, version):
    info = metadata["info"]
    if normalize(info["name"]) != normalize(name) or info["version"] != version:
        raise ValueError(f"Unexpected release metadata for {name} {version}")
    entry = select(metadata["urls"])
    filename = entry["filename"]
    url = entry["url"]
    digest = entry["digests"]["sha256"]
    parts = filename.split("-")
    if (
        len(parts) < 5 or normalize(parts[0]) != normalize(name) or parts[1] != version
        or
        not url.startswith("https://files.pythonhosted.org/")
        or not url.endswith("/" + filename)
        or not re.fullmatch(r"[0-9a-f]{64}", digest)
        or not re.fullmatch(r"[A-Za-z0-9_.+-]+\.whl", filename)
    ):
        raise ValueError(f"Unexpected wheel source for {name}")
    return entry


def cached_entry(cache, name, version):
    cache.mkdir(parents=True, exist_ok=True)
    target = cache / f"{name}-{version}.json"
    if target.is_file() and not target.is_symlink():
        try:
            entry = wheel_entry(json.loads(target.read_text()), name, version)
        except (OSError, ValueError, KeyError, TypeError, RuntimeError) as error:
            print(f"Invalid cached metadata for {name}: {error}", flush=True)
        else:
            print(f"Using cached metadata: {name} {version}", flush=True)
            return entry
    print(f"Fetching PyPI metadata: {name} {version}", flush=True)
    project = normalize(name)
    # Alternate official API endpoints, not third-party mirrors. Lowercase
    # normalized project paths are required by the Simple API.
    endpoints = (
        (f"https://pypi.org/pypi/{project}/{version}/json", False),
        (f"https://pypi.org/simple/{project}/", True),
    )
    with tempfile.TemporaryDirectory(prefix="pypi-", dir=cache) as folder:
        part = Path(folder) / "release.json"
        for url, simple in endpoints:
            try:
                fetch_metadata(url, part, simple)
                metadata = json.loads(part.read_text())
                if simple:
                    metadata = from_simple(metadata, name, version)
                entry = wheel_entry(metadata, name, version)
            except (subprocess.SubprocessError, OSError, ValueError, KeyError, TypeError,
                    RuntimeError) as error:
                print(f"PyPI endpoint failed: {url}: {error}", flush=True)
                continue
            part.write_text(json.dumps(metadata))
            part.replace(target)
            return entry
    raise RuntimeError(f"No verified PyPI metadata for {name} {version}")


def fetch_metadata(url, destination, simple):
    headers = ["--header", "Accept: application/vnd.pypi.simple.v1+json"] if simple else []
    subprocess.run([
        "curl", "--fail", "--location", "--proto", "=https", "--proto-redir", "=https",
        "--http1.1", "--connect-timeout", "20", "--max-time", "60",
        "--retry", "2", "--retry-all-errors", "--retry-max-time", "150",
        *headers, "--output", str(destination), url,
    ], check=True, timeout=215)


def from_simple(metadata, name, version):
    if normalize(metadata["name"]) != normalize(name):
        raise ValueError("Unexpected Simple API project")
    files = []
    for entry in metadata["files"]:
        filename = entry["filename"]
        if not filename.endswith(".whl"):
            continue
        parts = filename.split("-")
        if len(parts) < 5 or normalize(parts[0]) != normalize(name) or parts[1] != version:
            continue
        files.append({
            "filename": filename,
            "url": entry["url"],
            "digests": {"sha256": entry["hashes"]["sha256"]},
            "yanked": entry.get("yanked", False),
        })
    return {"info": {"name": name, "version": version}, "urls": files}


def main():
    sources = []
    names = []
    cache = Path(sys.argv[2])
    lock_path = Path(sys.argv[3])
    locked = json.loads(lock_path.read_text()) if lock_path.exists() else None
    if locked is not None and set(locked) != set(PINS):
        raise ValueError("Wheel lock projects do not match pins")
    resolved = {}
    for name, version in PINS.items():
        if locked is None:
            entry = cached_entry(cache, name, version)
        else:
            entry = wheel_entry({
                "info": {"name": name, "version": version},
                "urls": [locked[name]],
            }, name, version)
        resolved[name] = entry
        filename = entry["filename"]
        url = entry["url"]
        digest = entry["digests"]["sha256"]
        reviewed = {
            "PySide6-Essentials": "16f4b5e41daf49235ae048458243da9efe5f3d8040f9cc5aa454ce69893d3bd9",
            "shiboken6": "3bde565bb0890044b5c7f63808adddede5abc241e9395a2bfed61919884d6240",
        }
        if name in reviewed and digest != reviewed[name]:
            raise ValueError(f"Qt wheel differs from reviewed pruning input: {name}")
        names.append(filename)
        sources.append({"type": "file", "url": url, "sha256": digest, "dest-filename": filename})
    module = {
        "name": "python-wheels",
        "buildsystem": "simple",
        "build-commands": [
            "python3 -m pip install --no-index --no-deps --ignore-installed --prefix=/app "
            + " ".join(names),
            "PYTHONPATH=/app/lib/python3.13/site-packages python3 -m pip check",
            "PYTHONPATH=/app/lib/python3.13/site-packages python3 -c "
            + shlex.quote(
                "import importlib.metadata as m; "
                "from pathlib import Path; "
                f"pins = {PINS!r}; "
                "assert all(m.version(n) == v and "
                "Path(m.distribution(n).locate_file('')).is_relative_to('/app') "
                "for n, v in pins.items()), 'Pinned dependencies must resolve from /app'"
            ),
        ],
        "sources": sources,
    }
    Path(sys.argv[1]).write_text(json.dumps(module, indent=2) + "\n")
    Path(sys.argv[4]).write_text(json.dumps(resolved, indent=2) + "\n")


if __name__ == "__main__":
    main()
