"""Bounded, read-only analysis of launch logs; reports contain no raw log lines."""
import json
import os
import re
import stat
from dataclasses import asdict, dataclass
from pathlib import Path

from gameunfold.runners.prefix import safe_directory

MAX_BYTES = 4 * 1024**2


@dataclass(frozen=True)
class Finding:
    code: str
    detail: str = ""


@dataclass(frozen=True)
class Diagnosis:
    outcome: str
    exit_code: int | None
    findings: tuple[Finding, ...]
    truncated: bool


RULES = {
    "vulkan": (
        r"vk_error_(?:incompatible_driver|initialization_failed|device_lost"
        r"|out_of_device_memory)|(?:failed|unable) to (?:create"
        r"|initialize) (?:a )?vulkan (?:instance|device)|no vulkan (?:devices|adapters) found"
    ),
    "dxvk": (
        r"(?:dxvk.{0,100}(?:failed to|initialization failed|no adapters)"
        r"|failed to create d3d(?:9|11) device)"
    ),
    "vkd3d": (
        r"(?:vkd3d.{0,100}(?:failed to|initialization failed)|failed to create d3d12 device)"
    ),
    "dotnet": (
        r"(?:wine mono is not installed|(?:failed to load|could not load) (?:the )?clr"
        r"|hostfxr\.dll.{0,80}(?:not found|missing)|you must install (?:or update )?\.net)"
    ),
    "prefix": (
        r"(?:prefix not owned by you|wineprefix.{0,80}(?:not owned|not a directory"
        r"|permission denied)|invalid (?:managed directory|prefix directory)"
        r"|incomplete live prefix|selected prefix storage is unavailable)"
    ),
    "disk": r"no space left on device|disk quota exceeded|insufficient free disk space",
    "permission": r"permission denied|read-only file system",
    "runtime": (
        r"(?:umu-run not found|pressure-vessel.{0,100}(?:failed|error)|failed to (?:download"
        r"|install) (?:the )?(?:runtime|steam linux runtime))"
    ),
    "runner": r"selected proton installation (?:is unavailable|disappeared)",
    "gpu": r"gpu selection blocked:",
    "executable": (
        r"file does not have a windows executable signature|choose a local windows exe file"
        r"|bad exe format|exec format error"
    ),
    "crash": r"unhandled (?:page fault|exception)|segmentation fault|stack overflow|c0000005",
    "memory": r"cannot allocate memory|out of host memory",
    "dll_import": (
        r"(?:err:module:ldrinitializethunk.{0,160}c0000135|status[_ ]dll[_ ]not[_ ]found)"
    ),
    "lock": r"resource temporarily unavailable|would block",
    "missing_file": r"^file not found$|no such file or directory",
}
PATTERNS = {code: re.compile(pattern, re.IGNORECASE) for code, pattern in RULES.items()}
DLL = re.compile(
    r"err:module:(?:import_dll|load_dll)\s+(?:loading library|library)\s+"
    r'(?:L?")?([a-z0-9_.-]{1,100}\.dll)"?.{0,300}'
    r"(?:not found|failed \(error c0000135\))", re.IGNORECASE,
)
EXIT = re.compile(r"^UMU exit code: (-?\d{1,10})\s*$")
HEADERS = ("Runner:", "Prefix:", "GPU:", "Command:")


def analyze(text: str, *, exit_code=None, cancelled=False, failed=False,
            truncated=False, infer_exit=False) -> Diagnosis:
    findings = set()
    for line in text.splitlines():
        # Never interpret the launch command/paths as diagnostic messages.
        if line.startswith(HEADERS) or ":fixme:" in line.lower():
            continue
        line = line[:4096]
        if line == "[GameUnfold: launch output truncated]":
            truncated = True
        if infer_exit:
            match = EXIT.fullmatch(line)
            if match:
                exit_code = int(match.group(1))
        optional_upscaler = bool(re.match(
            r"^ProtonFixes(?:\[\d+\])?\s+WARN:.*\bupscaler_files\b", line, re.IGNORECASE,
        ))
        for code, pattern in PATTERNS.items():
            if code == "missing_file" and optional_upscaler:
                continue
            if pattern.search(line):
                findings.add(Finding(code))
        match = DLL.search(line)
        if match:
            name = match.group(1).lower()
            findings.add(Finding("missing_dll", name))
            if re.fullmatch(r"(?:vcruntime140(?:_1)?|msvcp140(?:_[12])?|concrt140)\.dll", name):
                findings.add(Finding("vc2022"))
            elif re.fullmatch(r"d3dx9_\d{1,2}\.dll", name):
                findings.add(Finding("d3dx9"))
            elif name in {"mscoree.dll", "hostfxr.dll"}:
                findings.add(Finding("dotnet"))
    if cancelled:
        outcome = "cancelled"
    elif failed or (exit_code is not None and exit_code != 0):
        outcome = "failure"
    elif exit_code == 0:
        outcome = "exit_zero"
    else:
        outcome = "unknown"
    truncated = truncated or len(findings) > 100
    ordered = tuple(sorted(findings, key=lambda f: (f.code, f.detail))[:100])
    return Diagnosis(outcome, exit_code, ordered, truncated)


def read_log(path: Path) -> tuple[str, bool]:
    """Open only regular files, never follow a terminal symlink or block on a FIFO."""
    fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW)
    with os.fdopen(fd, "rb") as handle:
        info = os.fstat(handle.fileno())
        if not stat.S_ISREG(info.st_mode):
            raise ValueError("Select a regular log file")
        if info.st_size <= MAX_BYTES:
            raw = handle.read(MAX_BYTES + 1)
            return raw[:MAX_BYTES].decode("utf-8", errors="replace"), len(raw) > MAX_BYTES
        first = handle.read(MAX_BYTES // 2)
        handle.seek(-MAX_BYTES // 2, os.SEEK_END)
        last = handle.read(MAX_BYTES // 2)
        # Discard partial boundary lines to avoid constructing false matches.
        first = first.rsplit(b"\n", 1)[0] if b"\n" in first else b""
        last = last.split(b"\n", 1)[1] if b"\n" in last else b""
        return (first + b"\n" + last).decode("utf-8", errors="replace"), True


def analyze_log(path: Path, **kwargs) -> Diagnosis:
    text, truncated = read_log(path)
    return analyze(text, truncated=truncated, **kwargs)


def combine(primary: Diagnosis, extra: Diagnosis) -> Diagnosis:
    findings = set(primary.findings) | set(extra.findings)
    return Diagnosis(
        primary.outcome, primary.exit_code,
        tuple(sorted(findings, key=lambda f: (f.code, f.detail))[:100]),
        primary.truncated or extra.truncated or len(findings) > 100,
    )


def save_report(result: Diagnosis, path: Path):
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    safe_directory(path.parent)
    directory = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        fd = os.open(path.name, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW,
                     0o600, dir_fd=directory)
    finally:
        os.close(directory)
    with os.fdopen(fd, "w", encoding="utf-8") as handle:
        json.dump({"schema": 1, **asdict(result)}, handle, ensure_ascii=False, indent=2)
