"""Official GE-Proton release discovery and verified installation."""
import fcntl
import hashlib
import json
import os
import re
import shutil
import stat
import tarfile
import tempfile
import time
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from urllib.parse import urlparse
from urllib.request import HTTPRedirectHandler, Request, build_opener

from gameunfold.runners.proton import valid_proton

API = "https://api.github.com/repos/GloriousEggroll/proton-ge-custom/releases?per_page=30"
RELEASE_BASE = "https://github.com/GloriousEggroll/proton-ge-custom/releases/download/"
MAX_ARCHIVE = 4 * 1024**3
MAX_EXTRACT = 20 * 1024**3
MAX_MEMBERS = 200_000
SPACE_RESERVE = 64 * 1024**2
SPACE_INTERVAL = 16 * 1024**2


@dataclass(frozen=True)
class Release:
    tag: str
    archive: str
    url: str
    checksum_url: str
    size: int


def check_cancel(cancel):
    if cancel():
        raise InterruptedError("Operation cancelled")


def official_url(url: str) -> bool:
    parsed = urlparse(url)
    return (
        parsed.scheme == "https"
        and parsed.netloc in {"api.github.com", "github.com", "release-assets.githubusercontent.com",
                              "objects.githubusercontent.com"}
        and not parsed.username
    )


class OfficialRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not official_url(newurl):
            raise ValueError("Unexpected redirect host")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def open_url(url: str):
    if not official_url(url):
        raise ValueError("Unexpected download host")
    response = build_opener(OfficialRedirect()).open(
        Request(url, headers={"User-Agent": "GameUnfold/0.0.5"}), timeout=20,
    )
    if not official_url(response.geturl()):
        response.close()
        raise ValueError("Unexpected redirect host")
    return response


def small_download(url: str, limit: int) -> bytes:
    with open_url(url) as response:
        payload = response.read(limit + 1)
    if len(payload) > limit:
        raise ValueError("Response exceeds size limit")
    return payload


def parse_releases(payload: list) -> list[Release]:
    result = []
    for item in payload:
        tag = item.get("tag_name", "")
        if (
            item.get("draft") or item.get("prerelease")
            or not re.fullmatch(r"GE-Proton[0-9][A-Za-z0-9._-]*", tag)
        ):
            continue
        assets = {a["name"]: a for a in item.get("assets", [])}
        archive = f"{tag}.tar.gz"
        checksum = f"{tag}.sha512sum"
        if archive not in assets or checksum not in assets:
            continue
        a, c = assets[archive], assets[checksum]
        base = f"{RELEASE_BASE}{tag}/"
        if (
            a.get("browser_download_url") != base + archive
            or c.get("browser_download_url") != base + checksum
        ):
            continue
        size = a.get("size", 0)
        if isinstance(size, int) and 0 < size <= MAX_ARCHIVE:
            result.append(Release(tag, archive, base + archive, base + checksum, size))
    return result


def list_releases() -> list[Release]:
    return parse_releases(json.loads(small_download(API, 8 * 1024**2)))


def checksum_for(text: str, filename: str) -> str:
    for line in text.splitlines():
        parts = line.strip().split(maxsplit=1)
        if len(parts) != 2 or parts[1].lstrip("*") != filename:
            continue
        if re.fullmatch(r"[0-9a-fA-F]{128}", parts[0]):
            return parts[0].lower()
    raise ValueError("Matching SHA-512 checksum not found")


def require_space(path, remaining=0):
    if shutil.disk_usage(path).free < remaining + SPACE_RESERVE:
        raise OSError("Insufficient free disk space (including Proton reserve)")


def download(release: Release, path: Path, cancel, progress):
    digest = hashlib.sha512()
    count = 0
    started = time.monotonic()
    next_check = 0
    require_space(path.parent, release.size)
    with open_url(release.url) as response, path.open("xb") as output:
        while True:
            check_cancel(cancel)
            if time.monotonic() - started > 7200:
                raise TimeoutError("Download exceeded time limit")
            chunk = response.read(1024**2)
            if not chunk:
                break
            count += len(chunk)
            if count > release.size or count > MAX_ARCHIVE:
                raise ValueError("Archive larger than expected")
            if count >= next_check:
                require_space(path.parent, release.size - count + len(chunk))
                next_check = count + SPACE_INTERVAL
            output.write(chunk)
            digest.update(chunk)
            progress(count * 90 // release.size)
    if count != release.size:
        raise ValueError("Incomplete download")
    require_space(path.parent)
    return digest.hexdigest()


def extract(archive: Path, staging: Path, tag: str, cancel):
    """Use Python's data filter plus release-root confinement and resource limits."""
    if not re.fullmatch(r"GE-Proton[0-9][A-Za-z0-9._-]*", tag):
        raise ValueError("Invalid release tag")
    return extract_tree(archive, staging, tag, cancel, mode="r:gz")


def extract_tree(archive, staging, tag, cancel, *, mode):
    """Extract one explicitly validated directory, using the same confinement for both providers."""
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,159}", tag):
        raise ValueError("Invalid archive root")
    staging = staging.resolve()
    root = staging / tag
    root.mkdir(mode=0o700)
    total = 0
    count = 0
    seen = {}
    with tarfile.open(archive, mode) as tar:
        for member in tar:
            check_cancel(cancel)
            count += 1
            name = PurePosixPath(member.name)
            if (
                name.is_absolute() or not name.parts or name.parts[0] != tag
                or ".." in name.parts or count > MAX_MEMBERS
                or len(os.fsencode(member.name)) > 4096 or len(name.parts) > 64
                or "\\" in member.name or any(ord(ch) < 32 for ch in member.name)
            ):
                raise ValueError("Unsafe archive path or member count")
            if member.size < 0:
                raise ValueError("Invalid archive member size")
            if name in seen and not (member.isdir() and seen[name]):
                raise ValueError("Duplicate archive member")
            seen[name] = member.isdir()
            total += member.size
            if total > MAX_EXTRACT:
                raise ValueError("Unpacked archive exceeds size limit")
            if not (member.isfile() or member.isdir() or member.issym() or member.islnk()):
                raise ValueError("Unsupported archive member")
            target = (staging / member.name).resolve()
            if not target.is_relative_to(root):
                raise ValueError("Archive member escapes release directory")
            if member.issym() or member.islnk():
                if (PurePosixPath(member.linkname).is_absolute()
                        or len(os.fsencode(member.linkname)) > 4096):
                    raise ValueError("Unsafe archive link")
                base = target.parent if member.issym() else staging
                linked = (base / member.linkname).resolve()
                if not linked.is_relative_to(root):
                    raise ValueError("Archive link escapes release directory")
            require_space(staging, member.size)
            tar.extract(member, path=staging, filter="data")
    require_space(staging)
    if not valid_proton(root):
        raise ValueError("Archive does not contain a valid Proton installation")
    return root


@contextmanager
def managed_lock(root: Path):
    """Lock a private regular inode without following the final path components."""
    root.mkdir(parents=True, exist_ok=True, mode=0o700)
    directory = os.open(root, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        info = os.fstat(directory)
        if info.st_uid != os.geteuid() or info.st_mode & 0o022:
            raise ValueError("Unsafe managed directory ownership or permissions")
        lock = os.open(
            ".lock", os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW | os.O_NONBLOCK,
            0o600, dir_fd=directory,
        )
        try:
            info = os.fstat(lock)
            if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.geteuid()
                    or info.st_nlink != 1 or info.st_mode & 0o022):
                raise ValueError("Unsafe managed lock file")
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            # Tighten legacy 0644 locks in place, never replace a locked inode.
            os.fchmod(lock, 0o600)
            current = os.stat(".lock", dir_fd=directory, follow_symlinks=False)
            if (current.st_dev, current.st_ino) != (info.st_dev, info.st_ino):
                raise ValueError("Managed lock changed during acquisition")
            yield
        finally:
            os.close(lock)
    finally:
        os.close(directory)


def install(release: Release, root: Path, cancel, progress) -> Path:
    if not re.fullmatch(r"GE-Proton[0-9][A-Za-z0-9._-]*", release.tag):
        raise ValueError("Invalid release tag")
    base = f"{RELEASE_BASE}{release.tag}/"
    if (
        release.archive != f"{release.tag}.tar.gz"
        or release.url != base + release.archive
        or release.checksum_url != base + f"{release.tag}.sha512sum"
        or not 0 < release.size <= MAX_ARCHIVE
    ):
        raise ValueError("Invalid official release metadata")
    with managed_lock(root):
        destination = root / release.tag
        if destination.exists() or destination.is_symlink():
            raise FileExistsError("Version already exists")
        if shutil.disk_usage(root).free < release.size * 4:
            raise OSError("Insufficient free disk space")
        check_cancel(cancel)
        expected = checksum_for(
            small_download(release.checksum_url, 65536).decode("utf-8"), release.archive,
        )
        with tempfile.TemporaryDirectory(prefix=".install-", dir=root) as temp:
            staging = Path(temp)
            archive = staging / "download.tar.gz"
            check_cancel(cancel)
            actual = download(release, archive, cancel, progress)
            if actual != expected:
                raise ValueError("SHA-512 checksum mismatch")
            check_cancel(cancel)
            progress(90)
            extracted = extract(archive, staging, release.tag, cancel)
            check_cancel(cancel)
            if destination.exists() or destination.is_symlink():
                raise FileExistsError("Version already exists")
            extracted.rename(destination)
    progress(100)
    return destination


def remove(path: Path, root: Path, preferred: str, *, references=None):
    with managed_lock(root):
        if path.is_symlink() or path.parent.resolve() != root.resolve():
            raise ValueError("Only managed installations can be removed")
        if preferred and path.resolve() == Path(preferred).resolve():
            raise ValueError("Default version cannot be removed")
        if not valid_proton(path) or path.name.startswith("."):
            raise ValueError("Invalid managed version")
        if references is not None:
            users = references(path.resolve())
            if users:
                raise ValueError("Proton is referenced by: " + "; ".join(users))
        shutil.rmtree(path)
