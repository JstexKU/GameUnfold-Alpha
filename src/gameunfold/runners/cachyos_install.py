"""Verified stable CachyOS SLR installation in the private managed runner root."""
import hashlib
import re
import shutil
import tempfile
import time
from pathlib import Path

from gameunfold.runners.cachyos_catalog import BASE, CachyRelease
from gameunfold.runners.cpu_arch import supports_architecture
from gameunfold.runners.releases import (
    MAX_ARCHIVE,
    SPACE_INTERVAL,
    check_cancel,
    checksum_for,
    extract_tree,
    managed_lock,
    open_url,
    require_space,
    small_download,
)


def validate_release(release):
    if not isinstance(release, CachyRelease):
        raise TypeError("Invalid CachyOS release")
    if not re.fullmatch(r"cachyos-[0-9]+(?:\.[0-9]+)+-[0-9]{8}-slr", release.tag):
        raise ValueError("Invalid CachyOS tag")
    stem = f"proton-{release.tag}-{release.architecture}"
    base = BASE + release.tag + "/"
    if (release.archive != stem + ".tar.xz"
            or release.checksum_url != base + stem + ".sha512sum"
            or not re.fullmatch(r"[a-f0-9]{64}", release.sha256)
            or type(release.size) is not int or not 0 < release.size <= MAX_ARCHIVE):
        raise ValueError("Invalid official CachyOS asset metadata")
    return base + release.archive


def download_verified(release, url, path, expected, cancel, progress):
    sha256 = hashlib.sha256()
    sha512 = hashlib.sha512()
    count = 0
    started = time.monotonic()
    next_check = 0
    require_space(path.parent, release.size)
    with open_url(url) as response, path.open("xb") as output:
        while True:
            check_cancel(cancel)
            if time.monotonic() - started > 7200:
                raise TimeoutError("Download exceeded time limit")
            chunk = response.read1(1024**2) if hasattr(response, "read1") else response.read(1024**2)
            if not chunk:
                break
            count += len(chunk)
            if count > release.size or count > MAX_ARCHIVE:
                raise ValueError("Archive larger than expected")
            if count >= next_check:
                require_space(path.parent, release.size - count + len(chunk))
                next_check = count + SPACE_INTERVAL
            output.write(chunk)
            sha256.update(chunk)
            sha512.update(chunk)
            progress(count * 90 // release.size)
    if count != release.size:
        raise ValueError("Incomplete download")
    require_space(path.parent)
    if sha256.hexdigest() != release.sha256 or sha512.hexdigest() != expected:
        raise ValueError("CachyOS archive checksum mismatch")


def install_cachyos(release, root, cancel, progress):
    url = validate_release(release)
    if not supports_architecture(release.architecture):
        raise ValueError("Selected CachyOS CPU architecture is unsupported or unconfirmed")
    root = Path(root)
    with managed_lock(root):
        destination = root / release.directory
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
            archive = staging / "download.tar.xz"
            download_verified(release, url, archive, expected, cancel, progress)
            check_cancel(cancel)
            progress(90)
            extracted = extract_tree(archive, staging, release.directory, cancel, mode="r:xz")
            check_cancel(cancel)
            if destination.exists() or destination.is_symlink():
                raise FileExistsError("Version already exists")
            extracted.rename(destination)
    progress(100)
    return destination
