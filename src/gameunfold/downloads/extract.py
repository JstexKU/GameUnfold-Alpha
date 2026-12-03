"""Read archives through libarchive; never delegate filesystem writes to it."""
import ctypes as C
import ctypes.util
import os
import shutil
import stat
import tempfile
import time
from contextlib import ExitStack, contextmanager
from dataclasses import dataclass
from pathlib import Path, PureWindowsPath

MAX_FILES = 100_000
MAX_BYTES = 512 * 1024**3
CHUNK = 1024**2
SPACE_RESERVE = 64 * 1024**2
SPACE_INTERVAL = 16 * 1024**2
MAX_PATH_BYTES = 4096


class Cancelled(RuntimeError):
    pass


@dataclass(frozen=True)
class Member:
    parts: tuple[str, ...]
    size: int
    directory: bool
    executable: bool


def safe_parts(name):
    if name.startswith("/"):
        raise ValueError("Unsafe archive path")
    name = name.rstrip("/")
    if name in ("", "."):
        return ()
    if "\\" in name or name.startswith("/") or PureWindowsPath(name).drive:
        raise ValueError("Unsafe archive path")
    parts = tuple(name.split("/"))
    if parts[0] == ".":
        parts = parts[1:]
    if not parts or len(parts) > 64 or len(os.fsencode(name)) > MAX_PATH_BYTES or any(
        part in ("", ".", "..") or len(os.fsencode(part)) > 255
        or any(ord(c) < 32 for c in part) for part in parts
    ):
        raise ValueError("Unsafe archive path")
    return parts


def library():
    # The loader can resolve the ABI SONAME via the AppImage library path
    # even when ldconfig's cache and compiler-based discovery cannot see it.
    name = C.util.find_library("archive") or "libarchive.so.13"
    lib = C.CDLL(name)
    ptr, string, integer = C.c_void_p, C.c_char_p, C.c_int
    signatures = {
        "archive_read_new": (ptr, []),
        "archive_read_free": (integer, [ptr]),
        "archive_error_string": (string, [ptr]),
        "archive_read_open_filenames": (integer, [ptr, C.POINTER(string), C.c_size_t]),
        "archive_read_next_header": (integer, [ptr, C.POINTER(ptr)]),
        "archive_read_data_skip": (integer, [ptr]),
        "archive_read_data": (C.c_ssize_t, [ptr, ptr, C.c_size_t]),
        "archive_read_add_passphrase": (integer, [ptr, string]),
        "archive_entry_pathname_utf8": (string, [ptr]),
        "archive_entry_pathname": (string, [ptr]),
        "archive_entry_filetype": (C.c_uint, [ptr]),
        "archive_entry_perm": (C.c_uint, [ptr]),
        "archive_entry_size": (C.c_int64, [ptr]),
        "archive_entry_size_is_set": (integer, [ptr]),
        "archive_entry_hardlink": (string, [ptr]),
        "archive_entry_symlink": (string, [ptr]),
    }
    for fmt in ("zip", "rar", "rar5", "7zip", "iso9660"):
        signatures["archive_read_support_format_" + fmt] = (integer, [ptr])
    for symbol, (restype, argtypes) in signatures.items():
        fn = getattr(lib, symbol)
        fn.restype = restype
        fn.argtypes = argtypes
    return lib


class Reader:
    def __init__(self, lib, handle):
        self.lib = lib
        self.handle = handle

    def check(self, status):
        if status != 0:
            message = self.lib.archive_error_string(self.handle)
            raise ValueError(message.decode("utf-8", "replace") if message else "Archive error")

    def members(self):
        entry = C.c_void_p()
        while True:
            status = self.lib.archive_read_next_header(self.handle, C.byref(entry))
            if status == 1:
                return
            self.check(status)
            lib = self.lib
            raw = lib.archive_entry_pathname_utf8(entry) or lib.archive_entry_pathname(entry)
            if raw is None:
                raise ValueError("Archive member without name")
            parts = safe_parts(os.fsdecode(raw))
            kind = lib.archive_entry_filetype(entry)
            if (
                lib.archive_entry_hardlink(entry) is not None
                or lib.archive_entry_symlink(entry) is not None
                or kind not in (stat.S_IFREG, stat.S_IFDIR)
            ):
                raise ValueError("Archive links and special files are not supported")
            directory = kind == stat.S_IFDIR
            if not directory and not lib.archive_entry_size_is_set(entry):
                raise ValueError("Archive member without declared size")
            size = 0 if directory else lib.archive_entry_size(entry)
            if size < 0 or (not parts and not directory):
                raise ValueError("Invalid archive member")
            yield Member(parts, size, directory, bool(lib.archive_entry_perm(entry) & 0o111))

    def skip(self):
        self.check(self.lib.archive_read_data_skip(self.handle))

    def copy(self, output, size, on_chunk, cancelled):
        buffer = C.create_string_buffer(CHUNK)
        written = 0
        while True:
            if cancelled():
                raise Cancelled("Extraction cancelled")
            count = self.lib.archive_read_data(self.handle, buffer, CHUNK)
            if count < 0:
                self.check(count)
            if count == 0:
                break
            written += count
            if written > size:
                raise ValueError("Archive member exceeds declared size")
            output.write(buffer.raw[:count])
            on_chunk(count)
        if written != size:
            raise ValueError("Archive member size mismatch")


@contextmanager
def open_reader(lib, names, password):
    handle = lib.archive_read_new()
    if not handle:
        raise MemoryError("Cannot allocate archive reader")
    reader = Reader(lib, handle)
    try:
        for fmt in ("zip", "rar", "rar5", "7zip", "iso9660"):
            reader.check(getattr(lib, "archive_read_support_format_" + fmt)(handle))
        if password:
            reader.check(lib.archive_read_add_passphrase(handle, password.encode("utf-8")))
        array = (C.c_char_p * (len(names) + 1))(*names, None)
        reader.check(lib.archive_read_open_filenames(handle, array, CHUNK))
        yield reader
    finally:
        lib.archive_read_free(handle)


def source_identity(fd):
    info = os.fstat(fd)
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns


def require_space(path, remaining):
    if shutil.disk_usage(path).free < remaining + SPACE_RESERVE:
        raise ValueError("Insufficient free disk space (including extraction reserve)")


def extract(sources, parent, *, password="", progress=lambda *_: None,
            cancelled=lambda: False, max_bytes=MAX_BYTES):
    """Two passes: validate manifest and space, then stream into a private new folder."""
    if not sources or len(sources) > 256:
        raise ValueError("Select 1 to 256 ordered archive volumes")
    parent = Path(parent).resolve(strict=True)
    if not parent.is_dir():
        raise ValueError("Select a destination directory")
    lib = library()
    with ExitStack() as stack:
        names = []
        identities = set()
        snapshots = []
        for source in sources:
            fd = os.open(source, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
            stack.callback(os.close, fd)
            info = os.fstat(fd)
            identity = (info.st_dev, info.st_ino)
            if not stat.S_ISREG(info.st_mode) or identity in identities:
                raise ValueError("Archive volumes must be distinct regular files")
            identities.add(identity)
            snapshots.append((fd, source_identity(fd)))
            names.append(os.fsencode(f"/proc/self/fd/{fd}"))
        manifest = []
        last_update = 0.0
        seen = {}
        total = 0
        with open_reader(lib, names, password) as reader:
            for member in reader.members():
                if cancelled():
                    raise Cancelled("Extraction cancelled")
                if len(manifest) >= MAX_FILES:
                    raise ValueError("Archive contains too many entries")
                if member.parts in seen and not (member.directory and seen[member.parts]):
                    raise ValueError("Duplicate archive path")
                seen[member.parts] = member.directory
                manifest.append(member)
                total += member.size
                if total > max_bytes:
                    raise ValueError("Archive exceeds extraction size limit")
                if time.monotonic() - last_update >= 0.1:
                    progress("inspect", len(manifest), 0)
                    last_update = time.monotonic()
                reader.skip()
        for member in manifest:
            for i in range(1, len(member.parts)):
                if seen.get(member.parts[:i]) is False:
                    raise ValueError("Archive file/directory conflict")
        def verify_sources():
            if any(source_identity(fd) != expected for fd, expected in snapshots):
                raise ValueError("Archive source changed during extraction")

        verify_sources()
        require_space(parent, total)
        if cancelled():
            raise Cancelled("Extraction cancelled")
        output = Path(tempfile.mkdtemp(prefix="GameUnfold-extracted-", dir=parent))
        written = 0
        next_space_check = 0

        def on_chunk(count):
            nonlocal written, last_update, next_space_check
            written += count
            if written >= next_space_check:
                require_space(output, total - written)
                next_space_check = written + SPACE_INTERVAL
            if time.monotonic() - last_update >= 0.1:
                progress("extract", written, total)
                last_update = time.monotonic()

        try:
            with open_reader(lib, names, password) as reader:
                index = 0
                for member in reader.members():
                    if cancelled():
                        raise Cancelled("Extraction cancelled")
                    if index >= len(manifest) or member != manifest[index]:
                        raise ValueError("Archive changed between passes")
                    index += 1
                    target = output.joinpath(*member.parts)
                    if member.directory:
                        target.mkdir(parents=True, exist_ok=True, mode=0o700)
                        reader.skip()
                    else:
                        target.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
                        with target.open("xb") as handle:
                            reader.copy(handle, member.size, on_chunk, cancelled)
                        target.chmod(0o700 if member.executable else 0o600)
                if index != len(manifest):
                    raise ValueError("Archive changed between passes")
            if cancelled():
                raise Cancelled("Extraction cancelled")
            verify_sources()
            require_space(output, 0)
            progress("extract", total, total)
            return output
        except BaseException:
            shutil.rmtree(output)
            raise
