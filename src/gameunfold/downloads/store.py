"""Persistent download records, independent of the optional native binding."""
import base64
import json
import os
import re
import stat
import tempfile
from dataclasses import asdict, dataclass
from pathlib import Path
from urllib.parse import parse_qs, urlsplit
from uuid import uuid4

MAX_TORRENT = 16 * 1024**2


@dataclass(frozen=True)
class Download:
    key: str
    source: str
    kind: str
    folder: str
    name: str


def magnet_source(value):
    value = value.strip()
    if len(value) > 16384 or any(ord(c) < 32 for c in value):
        raise ValueError("Invalid magnet URI")
    uri = urlsplit(value)
    if uri.scheme != "magnet" or uri.netloc or uri.path:
        raise ValueError("Expected a magnet URI")
    hashes = parse_qs(uri.query).get("xt", [])
    if not any(re.fullmatch(
        r"urn:(?:btih:(?:[a-f0-9]{40}|[a-z2-7]{32})|btmh:1220[a-f0-9]{64})", h, re.IGNORECASE,
    ) for h in hashes):
        raise ValueError("Magnet URI has no supported info hash")
    return value


def torrent_source(path):
    fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW)
    with os.fdopen(fd, "rb") as handle:
        if not stat.S_ISREG(os.fstat(handle.fileno()).st_mode):
            raise ValueError("Select a regular torrent file")
        data = handle.read(MAX_TORRENT + 1)
    if not data or len(data) > MAX_TORRENT:
        raise ValueError("Invalid torrent file size")
    return base64.b64encode(data).decode("ascii")


def validate_folder(record):
    folder = Path(record.folder)
    if not folder.is_absolute() or not folder.name.endswith(f"-{record.key}"):
        raise ValueError("Invalid managed download directory")
    if len(folder.name.encode("utf-8")) > 255:
        raise ValueError("Invalid managed download directory")
    if folder.is_symlink() or not folder.is_dir() or folder.resolve() != folder:
        raise ValueError("Download directory missing or changed")
    return folder


def validate_paths(folder, files, symlink_flag):
    """Reject symlink entries and existing links in all payload paths."""
    if files.num_files() > 100_000:
        raise ValueError("Torrent contains too many files")
    for index in range(files.num_files()):
        raw = files.file_path(index)
        parts = raw.split("/")
        if (
            not raw or "\\" in raw or any(p in ("", ".", "..") for p in parts)
            or files.file_flags(index) & symlink_flag
        ):
            raise ValueError("Unsafe torrent file path")
        current = folder
        for part in parts:
            current = current / part
            if current.is_symlink():
                raise ValueError("Symbolic link in download path")
            if current.exists():
                info = current.stat()
                if current != folder.joinpath(*parts):
                    if not stat.S_ISDIR(info.st_mode):
                        raise ValueError("Invalid payload parent")
                elif not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
                    raise ValueError("Unsafe existing payload file")


class Store:
    def __init__(self, root):
        self.root = Path(root)

    def path(self, key):
        if not re.fullmatch(r"[a-f0-9]{32}", key):
            raise ValueError("Invalid download identity")
        return self.root / f"{key}.json"

    def save(self, record):
        self.root.mkdir(parents=True, exist_ok=True, mode=0o700)
        with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", dir=self.root, delete=False,
        ) as handle:
            temporary = Path(handle.name)
            try:
                json.dump(asdict(record), handle, ensure_ascii=False)
                handle.flush()
                os.fsync(handle.fileno())
                temporary.replace(self.path(record.key))
            finally:
                temporary.unlink(missing_ok=True)

    def load(self):
        records = []
        errors = []
        for path in sorted(self.root.glob("*.json")):
            try:
                fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW)
                with os.fdopen(fd, "rb") as handle:
                    info = os.fstat(handle.fileno())
                    if (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1
                            or info.st_uid != os.geteuid() or info.st_mode & 0o022
                            or info.st_size > 2 * MAX_TORRENT):
                        raise ValueError("Invalid download record")
                    raw = handle.read(2 * MAX_TORRENT + 1)
                    if len(raw) > 2 * MAX_TORRENT:
                        raise ValueError("Invalid download record")
                record = Download(**json.loads(raw))
                if not all(isinstance(v, str) for v in asdict(record).values()):
                    raise ValueError("Invalid record fields")
                if self.path(record.key) != path or record.kind not in ("magnet", "torrent"):
                    raise ValueError("Invalid download record")
                if record.kind == "magnet":
                    magnet_source(record.source)
                records.append(record)
            except (OSError, ValueError, TypeError) as error:
                errors.append(f"{path.name}: {error}")
        return records, errors

    def create(self, source, kind, parent, name):
        parent = Path(parent).resolve(strict=True)
        if not parent.is_dir():
            raise ValueError("Select an existing download directory")
        key = uuid4().hex
        label = re.sub(r"[^\w.-]+", "-", name, flags=re.UNICODE).strip(".-_")
        label = label[:40] or "gameunfold"
        folder = parent / f"{label}-{key}"
        folder.mkdir(mode=0o700)
        record = Download(key, source, kind, str(folder), name)
        try:
            self.save(record)
        except (OSError, ValueError):
            folder.rmdir()
            raise
        return record

    def remove(self, key):
        self.path(key).unlink()
