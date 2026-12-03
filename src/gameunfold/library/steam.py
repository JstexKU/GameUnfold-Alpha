"""Bounded read-only discovery of locally installed Steam applications."""
import os
import re
import stat
from dataclasses import dataclass
from pathlib import Path

from gameunfold.storage.paths import xdg

MAX_VDF_BYTES = 4 * 1024**2
MAX_TOKENS = 100_000
MAX_DEPTH = 16
MAX_LIBRARIES = 128
MAX_ENTRIES = 20_000
APP_ID = re.compile(r"[1-9][0-9]{0,9}")
MANIFEST = re.compile(r"appmanifest_([1-9][0-9]{0,9})\.acf")
TOKEN = re.compile(r'\s+|//[^\n]*|"(?:\\.|[^"\\])*"|[{}]')


@dataclass(frozen=True)
class SteamGame:
    app_id: int
    name: str
    directory: Path
    library: Path


@dataclass(frozen=True)
class SteamScan:
    games: tuple[SteamGame, ...]
    libraries: tuple[Path, ...]
    issues: tuple[str, ...]
    limited: bool


# Known runtime IDs plus narrow name patterns; manifests do not reliably expose app type.
SERVICE_IDS = frozenset({
    1070560, 1161040, 1391110, 1628350, 1826330, 2180100, 3086180,
    3658110, 380870, 4628710,
})
SERVICE_NAME = re.compile(
    r"proton (?:experimental|hotfix|[0-9]+(?:[.-][0-9]+)*(?: beta)?|"
    r"battleye runtime|easyanticheat runtime|voice files)"
    r"|steam linux runtime(?: .+)?|steamworks common redistributables"
    r"|.+ dedicated server",
    re.IGNORECASE,
)


def is_service(game):
    return game.app_id in SERVICE_IDS or SERVICE_NAME.fullmatch(game.name.strip()) is not None


def parse_vdf(text):
    """Parse the quoted KeyValues subset used in local Steam manifests."""
    tokens = []
    pos = 0
    while pos < len(text):
        match = TOKEN.match(text, pos)
        if not match:
            raise ValueError("Unsupported Steam KeyValues syntax")
        raw = match.group()
        pos = match.end()
        if raw.isspace() or raw.startswith("//"):
            continue
        if len(tokens) >= MAX_TOKENS:
            raise ValueError("Steam KeyValues token limit exceeded")
        tokens.append(raw)
    index = 0

    def string(raw):
        if not raw.startswith('"'):
            raise ValueError("Expected quoted Steam KeyValues string")
        return re.sub(r'\\(["\\])', r'\1', raw[1:-1])

    def object_at(depth):
        nonlocal index
        if depth > MAX_DEPTH:
            raise ValueError("Steam KeyValues nesting limit exceeded")
        result = {}
        while index < len(tokens):
            if tokens[index] == "}":
                if depth == 0:
                    raise ValueError("Unexpected Steam KeyValues closing brace")
                index += 1
                return result
            key = string(tokens[index]).casefold()
            index += 1
            if index >= len(tokens) or key in result:
                raise ValueError("Incomplete or duplicate Steam KeyValues key")
            raw = tokens[index]
            index += 1
            result[key] = object_at(depth + 1) if raw == "{" else string(raw)
        if depth:
            raise ValueError("Unclosed Steam KeyValues object")
        return result

    return object_at(0)


def read_vdf(path):
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "rb") as handle:
        before = os.fstat(handle.fileno())
        if not stat.S_ISREG(before.st_mode) or before.st_size > MAX_VDF_BYTES:
            raise ValueError("Invalid Steam metadata file")
        raw = handle.read(MAX_VDF_BYTES + 1)
        after = os.fstat(handle.fileno())
        if (len(raw) > MAX_VDF_BYTES or before.st_size != after.st_size
                or before.st_mtime_ns != after.st_mtime_ns
                or before.st_ctime_ns != after.st_ctime_ns):
            raise ValueError("Steam metadata changed or exceeds size limit")
    return parse_vdf(raw.decode("utf-8-sig"))


def default_roots():
    home = Path.home()
    return (
        xdg("XDG_DATA_HOME", home / ".local/share") / "Steam",
        home / ".steam/steam",
        home / ".steam/root",
        home / ".var/app/com.valvesoftware.Steam/data/Steam",
        home / ".var/app/com.valvesoftware.Steam/.local/share/Steam",
    )


def app_from_manifest(path, library, app_id):
    data = read_vdf(path).get("appstate")
    if not isinstance(data, dict) or data.get("appid") != app_id:
        raise ValueError("Steam manifest AppID mismatch")
    name, folder, flags = (data.get(key) for key in ("name", "installdir", "stateflags"))
    if (not isinstance(name, str) or not name.strip() or len(name) > 512
            or any(ord(c) < 32 for c in name)
            or not isinstance(folder, str) or not folder or len(folder) > 255
            or folder in (".", "..") or "/" in folder or "\\" in folder
            or any(ord(c) < 32 for c in folder)
            or not isinstance(flags, str) or not re.fullmatch(r"[0-9]{1,10}", flags)):
        raise ValueError("Invalid Steam manifest fields")
    if not int(flags) & 4:
        return None
    common = (library / "steamapps/common").resolve(strict=True)
    if not common.is_relative_to(library):
        raise ValueError("Steam common directory escapes library")
    directory = (common / folder).resolve(strict=True)
    if not directory.is_relative_to(common) or directory == common or not directory.is_dir():
        raise ValueError("Invalid Steam installation directory")
    return SteamGame(int(app_id), name, directory, library)


def scan_steam(roots=None, cancelled=lambda: False):
    """No network, execution, Steam configuration changes or recursive game scans."""
    libraries = {}
    games = {}
    issues = []
    seen_roots = set()
    seen_issues = set()
    limited = False

    def check_cancel():
        if cancelled():
            raise InterruptedError("Steam scan cancelled")

    def report(path, error):
        nonlocal limited
        message = f"{path}: {error}"
        if message in seen_issues:
            return
        if len(issues) < 100:
            seen_issues.add(message)
            issues.append(message)
        else:
            limited = True

    def add_library(path):
        nonlocal limited
        if not path.is_absolute():
            raise ValueError("Steam library path must be absolute")
        resolved = path.resolve(strict=True)
        if not (resolved / "steamapps").is_dir():
            raise ValueError("Steam library unavailable")
        if resolved not in libraries:
            if len(libraries) >= MAX_LIBRARIES:
                limited = True
                return
            libraries[resolved] = None

    for root in default_roots() if roots is None else roots:
        check_cancel()
        root = Path(root)
        if not root.exists():
            continue
        try:
            root = root.resolve(strict=True)
            if root in seen_roots:
                continue
            seen_roots.add(root)
            add_library(root)
            steamapps = root / "steamapps"
            if steamapps.resolve(strict=True) != steamapps:
                raise ValueError("Unexpected steamapps directory link")
            folders = steamapps / "libraryfolders.vdf"
            if not folders.exists() and not folders.is_symlink():
                continue
            entries = read_vdf(folders).get("libraryfolders")
            if not isinstance(entries, dict):
                raise TypeError("Missing Steam libraryfolders object")
            for key, value in entries.items():
                check_cancel()
                if not key.isdecimal():
                    continue
                raw = value.get("path") if isinstance(value, dict) else value
                try:
                    if not isinstance(raw, str) or not raw or "\x00" in raw:
                        raise ValueError("Invalid Steam library path")
                    add_library(Path(raw))
                except (OSError, ValueError, RuntimeError, TypeError) as error:
                    report(Path(raw) if isinstance(raw, str) else folders, error)
        except InterruptedError:
            raise
        except (OSError, ValueError, RuntimeError, TypeError) as error:
            report(root, error)

    count = 0
    for library in libraries:
        check_cancel()
        try:
            steamapps = library / "steamapps"
            if steamapps.resolve(strict=True) != steamapps:
                raise ValueError("Unexpected steamapps directory link")
            with os.scandir(steamapps) as entries:
                for entry in entries:
                    check_cancel()
                    if count >= MAX_ENTRIES:
                        limited = True
                        break
                    count += 1
                    match = MANIFEST.fullmatch(entry.name)
                    if not match:
                        continue
                    try:
                        app_id = match.group(1)
                        if not APP_ID.fullmatch(app_id) or int(app_id) > 2**32 - 1:
                            raise ValueError("Invalid Steam AppID")
                        game = app_from_manifest(Path(entry.path), library, app_id)
                        if game:
                            games[(game.app_id, game.directory)] = game
                    except (OSError, ValueError, RuntimeError, TypeError) as error:
                        report(entry.path, error)
        except InterruptedError:
            raise
        except (OSError, ValueError, RuntimeError, TypeError) as error:
            report(library, error)
        if count >= MAX_ENTRIES:
            limited = True
            break
    return SteamScan(tuple(sorted(games.values(), key=lambda g: (
        g.name.casefold(), g.app_id, str(g.directory),
    ))), tuple(libraries), tuple(issues), limited)
