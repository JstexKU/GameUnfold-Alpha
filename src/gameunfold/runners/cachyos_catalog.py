"""Official CachyOS stable SLR release catalog."""
import json
import re
from dataclasses import dataclass

from gameunfold.runners.releases import MAX_ARCHIVE, small_download

API = "https://api.github.com/repos/CachyOS/proton-cachyos/releases?per_page=30"
BASE = "https://github.com/CachyOS/proton-cachyos/releases/download/"
PAGE = "https://github.com/CachyOS/proton-cachyos/releases/tag/"


@dataclass(frozen=True)
class CachyRelease:
    tag: str
    archive: str
    size: int
    sha256: str
    checksum_url: str

    @property
    def directory(self):
        return self.archive.removesuffix(".tar.xz")

    @property
    def architecture(self):
        return "x86_64_v3" if self.directory.endswith("-x86_64_v3") else "x86_64"

    @property
    def page(self):
        return PAGE + self.tag


def parse_catalog(payload):
    if not isinstance(payload, list):
        raise ValueError("Invalid CachyOS release catalog")  # noqa: TRY004 - invalid external JSON
    result = []
    seen = set()
    for item in payload[:30]:
        if not isinstance(item, dict) or item.get("draft") or item.get("prerelease"):
            continue
        tag = item.get("tag_name")
        if not isinstance(tag, str) or not re.fullmatch(r"cachyos-[0-9]+(?:\.[0-9]+)+-[0-9]{8}-slr", tag):
            continue
        assets = item.get("assets")
        if not isinstance(assets, list):
            continue
        by_name = {a["name"]: a for a in assets[:100] if isinstance(a, dict)
                   and isinstance(a.get("name"), str)}
        for architecture in ("x86_64", "x86_64_v3"):
            stem = f"proton-{tag}-{architecture}"
            name = stem + ".tar.xz"
            checksum = stem + ".sha512sum"
            asset = by_name.get(name, {})
            digest = asset.get("digest")
            size = asset.get("size")
            base = BASE + tag + "/"
            if (name in seen or not isinstance(digest, str)
                    or not re.fullmatch(r"sha256:[a-f0-9]{64}", digest)
                    or type(size) is not int or not 0 < size <= MAX_ARCHIVE
                    or asset.get("browser_download_url") != base + name
                    or by_name.get(checksum, {}).get("browser_download_url") != base + checksum):
                continue
            seen.add(name)
            result.append(CachyRelease(tag, name, size, digest[7:], base + checksum))
    return result


def list_cachyos_releases():
    return parse_catalog(json.loads(small_download(API, 8 * 1024**2)))
