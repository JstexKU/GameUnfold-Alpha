"""Fixed official Proton provider catalogs and verified gzip installation."""
import json
import re
import shutil
import tarfile
import tempfile
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

from gameunfold.runners.cachyos_install import download_verified
from gameunfold.runners.cpu_arch import supports_architecture
from gameunfold.runners.releases import (
    MAX_ARCHIVE,
    check_cancel,
    checksum_for,
    extract_tree,
    managed_lock,
    parse_releases,
    small_download,
)

REPOS = {
    "ge": "GloriousEggroll/proton-ge-custom",
    "umu": "Open-Wine-Components/umu-proton",
    "em": "BananaWorks07/Proton",
}
PATTERNS = {
    "ge": r"GE-Proton[0-9][A-Za-z0-9._-]{0,90}",
    "umu": r"UMU-Proton-[0-9][A-Za-z0-9._-]{0,90}",
    "em": r"EM-[0-9][A-Za-z0-9._-]{0,90}",
}


@dataclass(frozen=True)
class ProviderRelease:
    provider: str
    tag: str
    archive: str
    size: int
    sha256: str
    checksum_url: str

    @property
    def directory(self):
        return self.archive.removesuffix(".tar.gz").removesuffix(".tar.xz")

    @property
    def architecture(self):
        return "x86_64"

    @property
    def installable(self):
        return self.provider in ("ge", "umu")

    @property
    def page(self):
        return f"https://github.com/{REPOS[self.provider]}/releases/tag/{self.tag}"


def asset_names(provider, tag):
    if provider == "em":
        return ("proton-" + tag + ".tar.xz",)
    if provider == "ge":
        return (tag + "-x86_64.tar.gz",)
    return (tag + "-x86_64.tar.gz", tag + ".tar.gz")


def base_url(provider, tag):
    return f"https://github.com/{REPOS[provider]}/releases/download/{tag}/"


def parse_provider(payload, provider):
    if provider not in REPOS or not isinstance(payload, list):
        raise ValueError("Invalid provider catalog")
    result = []
    seen = set()
    for item in payload[:30]:
        if not isinstance(item, dict) or item.get("draft") or item.get("prerelease"):
            continue
        tag = item.get("tag_name")
        if not isinstance(tag, str) or not re.fullmatch(PATTERNS[provider], tag):
            continue
        assets = item.get("assets")
        if not isinstance(assets, list):
            continue
        by_name = {a["name"]: a for a in assets[:100] if isinstance(a, dict)
                   and isinstance(a.get("name"), str)}
        for name in asset_names(provider, tag):
            stem = name.removesuffix(".tar.gz").removesuffix(".tar.xz")
            checksum = stem + (".sha256sum" if provider == "em" else ".sha512sum")
            base = base_url(provider, tag)
            asset = by_name.get(name, {})
            size = asset.get("size")
            digest = asset.get("digest")
            if (name in seen or not isinstance(digest, str)
                    or not re.fullmatch(r"sha256:[a-f0-9]{64}", digest)
                    or type(size) is not int or not 0 < size <= MAX_ARCHIVE
                    or asset.get("browser_download_url") != base + name
                    or by_name.get(checksum, {}).get("browser_download_url") != base + checksum):
                continue
            seen.add(name)
            result.append(ProviderRelease(provider, tag, name, size, digest[7:], base + checksum))
    return result


def list_provider(provider):
    if provider not in REPOS:
        raise ValueError("Unknown Proton provider")
    url = f"https://api.github.com/repos/{REPOS[provider]}/releases?per_page=30"
    payload = json.loads(small_download(url, 8 * 1024**2))
    modern = parse_provider(payload, provider)
    if provider != "ge":
        return modern
    # Preserve older GE releases whose official assets use the unsuffixed name.
    legacy = []
    for item in payload[:30]:
        if (not isinstance(item, dict) or not isinstance(item.get("tag_name"), str)
                or not isinstance(item.get("assets"), list)):
            continue
        safe = {**item, "assets": [a for a in item["assets"][:100]
                                  if isinstance(a, dict) and isinstance(a.get("name"), str)]}
        legacy.extend(parse_releases([safe]))
    return sorted([*modern, *legacy], key=lambda release: tuple(
        int(number) for number in re.findall(r"[0-9]+", release.tag)
    ), reverse=True)


def validate_release(release):
    if not isinstance(release, ProviderRelease):
        raise TypeError("Invalid provider release")
    if (not release.installable or not re.fullmatch(PATTERNS[release.provider], release.tag)
            or release.archive not in asset_names(release.provider, release.tag)
            or not re.fullmatch(r"[a-f0-9]{64}", release.sha256)
            or type(release.size) is not int or not 0 < release.size <= MAX_ARCHIVE):
        raise ValueError("Invalid or unsupported provider release")
    base = base_url(release.provider, release.tag)
    if release.checksum_url != base + release.directory + ".sha512sum":
        raise ValueError("Invalid provider checksum URL")
    return base + release.archive


def extract_provider(archive, staging, release, cancel):
    check_cancel(cancel)
    # Official packages may use either the bare release tag or architecture-specific root.
    # Choose only from those two exact names; the shared extractor confines every member.
    with tarfile.open(archive, "r:gz") as tar:
        first = tar.next()
        parts = PurePosixPath(first.name).parts if first else ()
        if not parts or parts[0] not in (release.tag, release.directory):
            raise ValueError("Unexpected provider archive root")
        root = parts[0]
    return extract_tree(archive, staging, root, cancel, mode="r:gz")


def install_provider(release, root, cancel, progress):
    url = validate_release(release)
    if not supports_architecture(release.architecture):
        raise ValueError("Unsupported CPU architecture")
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
            archive = staging / "download.tar.gz"
            download_verified(release, url, archive, expected, cancel, progress)
            check_cancel(cancel)
            progress(90)
            extracted = extract_provider(archive, staging, release, cancel)
            check_cancel(cancel)
            if destination.exists() or destination.is_symlink():
                raise FileExistsError("Version already exists")
            extracted.rename(destination)
    progress(100)
    return destination
