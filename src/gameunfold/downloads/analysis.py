"""Bounded, read-only content classification. Never runs or extracts files."""
import os
import re
import stat
import struct
from dataclasses import dataclass
from pathlib import Path

from gameunfold.downloads.candidates import Candidate, is_helper, rank
from gameunfold.downloads.installers import Evidence, Plan, build_plans, msi_evidence, pe_evidence

MAX_ENTRIES = 20_000
MAX_DEPTH = 12
MAX_FINDINGS = 500
MAX_PE_OFFSET = 1024**2

INSTALLER = re.compile(
    r"(?:^|[_. -])(?:setup|install|installer)(?:[_. -]|$)|^setup[0-9]",
    re.IGNORECASE,
)
AUXILIARY = re.compile(
    r"^(?:unins\d*|uninstall(?:er)?|crash(?:report(?:client|er)?|handler|pad_handler)"
    r"|unitycrashhandler(?:32|64)?|vc_redist.*|vcredist.*|dxsetup|dotnet.*"
    r"|ue4prereqsetup.*|ueprereqsetup.*|redist.*|eac.*|easyanticheat.*"
    r"|epicwebhelper|unrealcefsubprocess|steamwebhelper)$",
    re.IGNORECASE,
)
DEPENDENCY_DIRS = {"_commonredist", "redist", "redistributables", "prerequisites", "_redist"}


@dataclass(frozen=True)
class Finding:
    path: str
    kind: str
    detail: str
    size: int
    score: int = 0
    evidence: Evidence | None = None


@dataclass(frozen=True)
class Scan:
    root: str
    entries: int
    findings: tuple[Finding, ...]
    recommendation: str
    limited: bool
    skipped: int
    plans: tuple[Plan, ...] = ()
    candidates: tuple[Candidate, ...] = ()


def classify(fd, name, info):
    """Recognize signatures; installer/game distinction is explicitly heuristic."""
    head = os.pread(fd, 4096, 0)
    suffix = Path(name).suffix.lower()
    stem = Path(name).stem.lower()
    if head.startswith(b"7z\xbc\xaf\x27\x1c"):
        return "archive", "7z", 0
    if head.startswith((b"Rar!\x1a\x07\x00", b"Rar!\x1a\x07\x01\x00")):
        return "archive", "RAR", 0
    if head.startswith((b"PK\x03\x04", b"PK\x05\x06", b"PK\x07\x08")):
        return "archive", "ZIP", 0
    if head.startswith(b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"):
        evidence = msi_evidence(fd, info.st_size)
        if evidence:
            if suffix in {".bak", ".old", ".backup", ".orig"}:
                return "backup", "MSI package signature", 0
            return "installer", "MSI package signature", 0, evidence
        if suffix == ".msi":
            return "installer", "MSI candidate (OLE + extension)", 0
        return "container", "OLE compound file", 0
    if head.startswith(b"MZ"):
        if len(head) < 64:
            return "unknown", "MZ without complete PE header", 0
        offset = struct.unpack_from("<I", head, 60)[0]
        if not 64 <= offset <= MAX_PE_OFFSET:
            return "unknown", "Invalid or unsupported PE offset", 0
        pe = os.pread(fd, 26, offset)
        if len(pe) < 26 or pe[:4] != b"PE\x00\x00":
            return "unknown", "MZ without PE signature", 0
        machine = struct.unpack_from("<H", pe, 4)[0]
        flags = struct.unpack_from("<H", pe, 22)[0]
        optional_size = struct.unpack_from("<H", pe, 20)[0]
        magic = struct.unpack_from("<H", pe, 24)[0]
        if flags & 0x2000:
            return "dependency", "PE DLL", 0
        if not flags & 2 or optional_size < 2 or magic not in (0x10B, 0x20B):
            return "unknown", "Unsupported PE header", 0
        architecture = {0x14C: "x86", 0x8664: "x86_64", 0xAA64: "ARM64"}.get(
            machine, "unknown architecture",
        )
        if suffix in {".bak", ".old", ".backup", ".orig"}:
            return "backup", architecture, 0
        if suffix != ".exe":
            return "unknown", "PE without EXE extension", 0
        if AUXILIARY.fullmatch(stem):
            return "auxiliary", architecture, 0
        evidence = pe_evidence(fd, info.st_size, offset, architecture)
        if evidence:
            return "installer", f"{evidence.technology}; PE {architecture}", 0, evidence
        if INSTALLER.search(stem):
            return "installer", f"PE {architecture}; filename heuristic", 0
        score = 20
        if stem.endswith(("-win64-shipping", "-win32-shipping")):
            score += 15
        if "launcher" in stem:
            score -= 5
        return "windows", architecture, score
    if head.startswith(b"\x7fELF"):
        if len(head) >= 20 and head[4] in (1, 2) and head[5] in (1, 2):
            endian = "<" if head[5] == 1 else ">"
            elf_type = struct.unpack_from(endian + "H", head, 16)[0]
            if elf_type in (2, 3) and info.st_mode & 0o111 and ".so" not in name.lower():
                return "linux", "ELF executable candidate", 10
            return "dependency", "ELF non-executable or shared object", 0
        return "unknown", "Incomplete ELF header", 0
    if info.st_size >= 32774 and os.pread(fd, 5, 32769) == b"CD001":
        return "iso", "ISO 9660 signature", 0
    if suffix in {".exe", ".msi", ".zip", ".rar", ".7z", ".iso", ".appimage"}:
        return "unknown", "Extension without recognized signature", 0
    return None


def recommendation(findings, limited):
    kinds = {item.kind for item in findings}
    actionable = kinds & {"windows", "linux", "installer", "archive", "iso"}
    if limited or len(actionable) > 1:
        return "review"
    return next(iter(actionable)) if actionable else "unknown"


def scan(root, *, max_entries=MAX_ENTRIES, max_depth=MAX_DEPTH,
         max_findings=MAX_FINDINGS, cancelled=lambda: False):
    root = Path(root).absolute()
    flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_NONBLOCK
    root_fd = os.open(root, flags)
    found = []
    sidecars = []
    inventory = []
    entries = skipped = 0
    limited = False

    def visit(directory_fd, prefix, depth):
        nonlocal entries, skipped, limited
        with os.scandir(directory_fd) as listing:
            for entry in listing:
                if cancelled() or entries >= max_entries or len(found) >= max_findings:
                    limited = True
                    return
                entries += 1
                relative = prefix / entry.name
                try:
                    info = entry.stat(follow_symlinks=False)
                    if stat.S_ISDIR(info.st_mode):
                        if depth >= max_depth:
                            limited = True
                            continue
                        child = os.open(entry.name, flags, dir_fd=directory_fd)
                        try:
                            visit(child, relative, depth + 1)
                        finally:
                            os.close(child)
                    elif stat.S_ISREG(info.st_mode):
                        fd = os.open(
                            entry.name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK,
                            dir_fd=directory_fd,
                        )
                        try:
                            current = os.fstat(fd)
                            if not stat.S_ISREG(current.st_mode):
                                skipped += 1
                                continue
                            inventory.append(str(relative))
                            if relative.suffix.lower() in {".bin", ".cab", ".hdr"}:
                                sidecars.append((str(relative), current.st_size))
                            result = classify(fd, entry.name, current)
                        finally:
                            os.close(fd)
                        if result:
                            kind, detail, score = result[:3]
                            evidence = result[3] if len(result) == 4 else None
                            if kind in {"windows", "installer"} and any(
                                part.lower() in DEPENDENCY_DIRS for part in prefix.parts
                            ):
                                kind, score = "dependency", 0
                            if kind == "windows" and is_helper(str(relative)):
                                kind, score = "auxiliary", 0
                            if kind == "windows" and not prefix.parts:
                                score += 20
                            found.append(Finding(
                                str(relative), kind, detail, current.st_size, score, evidence,
                            ))
                    else:
                        skipped += 1
                except OSError:
                    skipped += 1
                    limited = True

    try:
        visit(root_fd, Path(), 0)
    finally:
        os.close(root_fd)
    found.sort(key=lambda item: (-item.score, item.kind, item.path.casefold()))
    plans = build_plans(found, sidecars, limited)
    return Scan(
        str(root), entries, tuple(found), recommendation(found, limited), limited, skipped, plans,
        rank(found, inventory),
    )
