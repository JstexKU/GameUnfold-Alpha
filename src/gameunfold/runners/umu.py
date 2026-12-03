"""Official UMU zipapp catalog and verified, versioned private installation."""
import hashlib
import json
import os
import re
import shutil
import stat
import tarfile
import tempfile
import zipfile
from dataclasses import dataclass
from pathlib import Path

from gameunfold.hardware.sandbox import is_flatpak
from gameunfold.runners.releases import check_cancel, managed_lock, small_download
from gameunfold.storage.paths import Paths

REPO = "Open-Wine-Components/umu-launcher"
API = f"https://api.github.com/repos/{REPO}/releases?per_page=30"
BASE = f"https://github.com/{REPO}/releases/download/"
VERSION = r"[0-9]{1,5}\.[0-9]{1,5}\.[0-9]{1,5}"
MAX_ZIPAPP = 16 * 1024**2
# GU-044: managed upstream zipapps remain unapproved for the native Alpha.
# No environment/config override; re-enable only after a reviewed code change.
MANAGED_UMU_PAUSED = True


@dataclass(frozen=True)
class UmuRelease:
    version: str
    size: int
    sha256: str

    @property
    def filename(self):
        return f"umu-launcher-{self.version}-zipapp.tar"

    @property
    def url(self):
        return f"{BASE}{self.version}/{self.filename}"


def managed_umu_root():
    return Paths.discover().data / "runners" / "umu"


def validate(release):
    if (not isinstance(release, UmuRelease)
            or not isinstance(release.version, str)
            or not re.fullmatch(VERSION, release.version)
            or type(release.size) is not int or not 0 < release.size <= MAX_ZIPAPP
            or not isinstance(release.sha256, str)
            or not re.fullmatch(r"[0-9a-f]{64}", release.sha256)):
        raise ValueError("Invalid official UMU release")


def parse_releases(payload):
    if not isinstance(payload, list):
        raise TypeError("Invalid UMU release catalog")
    found = {}
    for item in payload[:30]:
        if not isinstance(item, dict) or item.get("draft") or item.get("prerelease"):
            continue
        version = item.get("tag_name")
        assets = item.get("assets")
        if not isinstance(version, str) or not re.fullmatch(VERSION, version):
            continue
        if not isinstance(assets, list):
            continue
        matches = [a for a in assets[:100] if isinstance(a, dict)
                   and a.get("name") == f"umu-launcher-{version}-zipapp.tar"]
        if len(matches) != 1:
            continue
        asset = matches[0]
        digest = asset.get("digest")
        if not isinstance(digest, str) or not digest.startswith("sha256:"):
            continue
        release = UmuRelease(version, asset.get("size"), digest[7:])
        try:
            validate(release)
        except ValueError:
            continue
        if asset.get("browser_download_url") == release.url:
            found[version] = release
    return sorted(found.values(), key=lambda r: tuple(map(int, r.version.split("."))), reverse=True)


def list_releases():
    if MANAGED_UMU_PAUSED:
        return []
    return parse_releases(json.loads(small_download(API, 8 * 1024**2)))


def extract_zipapp(archive, destination, cancel):
    """Copy only the exact upstream regular file; never extract archive links."""
    selected = None
    seen = set()
    with tarfile.open(archive, "r:") as tar:
        for index, member in enumerate(tar):
            check_cancel(cancel)
            name = member.name.rstrip("/")
            if index >= 8 or name in seen:
                raise ValueError("Unexpected UMU archive members")
            seen.add(name)
            if name == "umu" and member.isdir():
                continue
            if name == "umu/umu_run.py" and member.issym() and member.linkname == "umu-run":
                continue
            if name != "umu/umu-run" or not member.isfile() or not 0 < member.size <= MAX_ZIPAPP:
                raise ValueError("Unexpected UMU archive member")
            handle = tar.extractfile(member)
            if handle is None:
                raise ValueError("Missing UMU executable")
            with handle:
                selected = handle.read(MAX_ZIPAPP + 1)
            if len(selected) != member.size:
                raise ValueError("Incomplete UMU executable")
    if selected is None:
        raise ValueError("Missing UMU executable")
    check_cancel(cancel)
    destination.write_bytes(selected)
    # Inspect without executing arbitrary code or unpacking the zipapp.
    if not selected.startswith(b"#!/usr/bin/env python3\n") or not zipfile.is_zipfile(destination):
        raise ValueError("Invalid UMU zipapp")
    with zipfile.ZipFile(destination) as package:
        if package.namelist().count("__main__.py") != 1:
            raise ValueError("Invalid UMU zipapp entry point")
    destination.chmod(0o700)


def installed_versions(root):
    """Read verified receipts and reject changed executable contents."""
    if MANAGED_UMU_PAUSED:
        return ()
    versions = []
    try:
        children = tuple(root.iterdir())
    except OSError:
        return ()
    for folder in children:
        try:
            if not re.fullmatch(VERSION, folder.name) or folder.is_symlink() or not folder.is_dir():
                continue
            executable = folder / "umu-run"
            receipt = folder / "receipt.json"
            if executable.is_symlink() or receipt.is_symlink():
                continue
            info = executable.stat()
            if not stat.S_ISREG(info.st_mode) or not 0 < info.st_size <= MAX_ZIPAPP:
                continue
            if (not info.st_mode & stat.S_IXUSR or not receipt.is_file()
                    or receipt.stat().st_size > 4096):
                continue
            with receipt.open("rb") as handle:
                data = json.loads(handle.read(4097))
            if (data["version"] == folder.name
                    and data["executable_sha256"] == hashlib.sha256(executable.read_bytes()).hexdigest()):
                versions.append(folder.name)
        except (OSError, ValueError, KeyError, TypeError):
            continue
    return tuple(sorted(versions, key=lambda v: tuple(map(int, v.split("."))), reverse=True))


def install(release, root, cancel, progress):
    if MANAGED_UMU_PAUSED:
        raise ValueError("Managed UMU temporarily unavailable; use system UMU")
    validate(release)
    with managed_lock(root):
        destination = root / release.version
        if destination.exists() or destination.is_symlink():
            raise FileExistsError("UMU version already exists")
        check_cancel(cancel)
        progress(0)
        payload = small_download(release.url, release.size)
        check_cancel(cancel)
        if len(payload) != release.size or hashlib.sha256(payload).hexdigest() != release.sha256:
            raise ValueError("UMU archive checksum mismatch")
        progress(60)
        with tempfile.TemporaryDirectory(prefix=".install-", dir=root) as folder:
            staging = Path(folder)
            archive = staging / "download.tar"
            archive.write_bytes(payload)
            version = staging / release.version
            version.mkdir(mode=0o700)
            executable = version / "umu-run"
            extract_zipapp(archive, executable, cancel)
            receipt = {
                "version": release.version,
                "archive_sha256": release.sha256,
                "executable_sha256": hashlib.sha256(executable.read_bytes()).hexdigest(),
                "source": release.url,
            }
            (version / "receipt.json").write_text(json.dumps(receipt, indent=2) + "\n")
            check_cancel(cancel)
            if destination.exists() or destination.is_symlink():
                raise FileExistsError("UMU version already exists")
            version.rename(destination)
    progress(100)
    return destination / "umu-run"


def selection_path():
    return Paths.discover().config / "umu-selection"


def selected_version():
    """Absent preference preserves system behavior; invalid state fails closed."""
    if is_flatpak():
        return "bundled"
    path = selection_path()
    try:
        if path.is_symlink():
            return "invalid"
        if not path.exists():
            return "system"
        if not path.is_file() or path.stat().st_size > 128:
            return "invalid"
        with path.open(encoding="ascii") as handle:
            value = handle.read(129).strip()
    except (OSError, UnicodeError):
        return "invalid"
    return value if value == "system" or re.fullmatch(VERSION, value) else "invalid"


def select_version(version):
    if is_flatpak():
        raise ValueError("Flatpak uses its bundled UMU")
    if MANAGED_UMU_PAUSED and version != "system":
        raise ValueError("Managed UMU temporarily unavailable; select system UMU")
    if version != "system" and version not in installed_versions(managed_umu_root()):
        raise ValueError("Managed UMU version is unavailable or changed")
    path = selection_path()
    with (
        managed_lock(path.parent / "umu-selection-lock"),
        tempfile.TemporaryDirectory(prefix=".umu-selection-", dir=path.parent) as folder,
    ):
        staged = Path(folder) / "selection"
        staged.write_text(version + "\n", encoding="ascii")
        staged.chmod(0o600)
        staged.replace(path)


def resolve_umu():
    """Single entry point for launch, preflight and diagnostics."""
    version = selected_version()
    if version in ("system", "bundled"):
        return shutil.which("umu-run")
    if MANAGED_UMU_PAUSED or version not in installed_versions(managed_umu_root()):
        return None
    executable = managed_umu_root() / version / "umu-run"
    if not os.access(executable, os.X_OK) or not shutil.which("python3"):
        return None
    return str(executable)
