"""Read-only, bounded installer evidence and preliminary plans.

No executable launch, unpacking, command execution or trust decision.
"""
import os
import re
import struct
from dataclasses import dataclass
from pathlib import Path

WINDOW = 1024**2
MSI_CLSID = bytes.fromhex("84100c0000000000c000000000000046")
INNO_LOADER = re.compile(
    rb"rDlPtS(?:0[24567]\x87eVx|\xcd\xe6\xd7\{\x0b\*)|nS5W7dT\x83\xaa\x1b\x0fj"
)
INNO_DATA = re.compile(rb"Inno Setup Setup Data \(\d+\.\d+(?:\.\d+){0,2}\)")
NSIS = b"\xef\xbe\xad\xdeNullsoftInst"
SFX = (
    (b"7z\xbc\xaf\x27\x1c", "7z SFX"),
    (b"Rar!\x1a\x07", "RAR SFX"),
    (b"PK\x03\x04", "ZIP SFX"),
)


@dataclass(frozen=True)
class Evidence:
    technology: str
    confidence: str
    architecture: str
    reason: str


@dataclass(frozen=True)
class Plan:
    path: str
    evidence: Evidence
    action: str
    companions: tuple[str, ...]
    missing: tuple[int, ...]
    empty: tuple[str, ...]
    completeness: str


def msi_evidence(fd, size):
    header = os.pread(fd, 512, 0)
    if len(header) != 512 or header[:8] != b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1":
        return None
    major, byte_order, shift = struct.unpack_from("<HHH", header, 26)
    if byte_order != 0xFFFE or (major, shift) not in {(3, 9), (4, 12)}:
        return None
    sector = struct.unpack_from("<I", header, 48)[0]
    offset = (sector + 1) << shift
    if sector >= 0xFFFFFFFA or offset + 128 > size:
        return None
    root = os.pread(fd, 128, offset)
    if len(root) != 128 or root[66] != 5 or root[80:96] != MSI_CLSID:
        return None
    return Evidence("MSI", "signature", "unknown", "msi_root_clsid")


def overlay_offset(fd, size, pe_offset):
    """Find end of section raw data; reject malformed/out-of-file bounds."""
    coff = os.pread(fd, 24, pe_offset)
    if len(coff) != 24 or coff[:4] != b"PE\x00\x00":
        return None
    sections = struct.unpack_from("<H", coff, 6)[0]
    optional_size = struct.unpack_from("<H", coff, 20)[0]
    start = pe_offset + 24 + optional_size
    end = start + sections * 40
    if not 1 <= sections <= 96 or end > size:
        return None
    table = os.pread(fd, sections * 40, start)
    if len(table) != sections * 40:
        return None
    for pos in range(0, len(table), 40):
        length, offset = struct.unpack_from("<II", table, pos + 16)
        if length:
            if offset < start + sections * 40 or offset + length > size:
                return None
            end = max(end, offset + length)
    return end


def contains_marker(data, marker):
    return marker.encode("ascii") in data or marker.encode("utf-16-le") in data


def pe_evidence(fd, size, pe_offset, architecture):
    overlay = overlay_offset(fd, size, pe_offset)
    if overlay is None:
        return None
    head = os.pread(fd, min(WINDOW, overlay), 0)
    tail = os.pread(fd, min(WINDOW, size), max(0, size - WINDOW))
    payload = os.pread(fd, WINDOW, overlay)
    regions = (head, payload, tail)
    inno = any(INNO_LOADER.search(block) or INNO_DATA.search(block) for block in regions)
    if inno:
        gog = any(contains_marker(block, "GOG.com") for block in regions)
        return Evidence(
            "GOG / Inno Setup" if gog else "Inno Setup",
            "heuristic" if gog else "signature", architecture,
            "gog_marker" if gog else "inno_marker",
        )
    pos = payload.find(NSIS)
    while pos >= 0:
        start = pos - 4
        if start >= 0 and start + 28 <= len(payload) and (overlay + start) % 512 == 0:
            flags, _, _, _, _, header_size, archive_size = struct.unpack_from(
                "<7I", payload, start,
            )
            if (flags & ~0xF == 0 and 0 < header_size
                    and 28 <= archive_size <= size - overlay - start):
                return Evidence("NSIS", "signature", architecture, "nsis_header")
        pos = payload.find(NSIS, pos + 1)
    if any(
        contains_marker(block, "InstallShield") and (
            contains_marker(block, "InstallScript")
            or contains_marker(block, "InstallShield Wizard")
        )
        for block in regions
    ):
        return Evidence("InstallShield", "heuristic", architecture, "installshield_markers")
    for magic, technology in SFX:
        # Only an archive at the beginning of the PE overlay (allow small zero padding).
        candidate = payload[:4096].lstrip(b"\0")
        if candidate.startswith(magic):
            return Evidence(technology, "heuristic", architecture, "sfx_overlay")
    return None


def fallback_evidence(detail):
    if detail.startswith("MSI candidate"):
        return Evidence("MSI", "heuristic", "unknown", "ole_extension")
    arch = detail.removeprefix("PE ").split(";", 1)[0]
    return Evidence("Unknown EXE installer", "heuristic", arch, "filename")


def build_plans(findings, sidecars, limited):
    """Associate same-directory, same-stem components without asserting full integrity."""
    result = []
    by_directory = {}
    for path, size in sidecars:
        p = Path(path)
        by_directory.setdefault(p.parent, []).append((p, size))
    for finding in findings:
        if finding.kind != "installer":
            continue
        evidence = finding.evidence or fallback_evidence(finding.detail)
        p = Path(finding.path)
        stem = p.stem.casefold()
        numbers = set()
        companions, empty = [], []
        for sibling, size in by_directory.get(p.parent, ()):
            name = sibling.name.casefold()
            numbered = re.fullmatch(re.escape(stem) + r"[-_](\d{1,4})\.bin", name)
            if numbered:
                number = int(numbered[1])
                if 0 < number <= 9999:
                    numbers.add(number)
            if numbered or name in {stem + ".bin", stem + ".cab"} or (
                evidence.technology == "InstallShield"
                and re.fullmatch(r"data\d{1,4}\.cab|data\d{1,4}\.hdr|layout\.bin", name)
            ):
                companions.append(str(sibling))
                if size == 0:
                    empty.append(str(sibling))
        missing = tuple(sorted(set(range(1, max(numbers, default=0) + 1)) - numbers))
        state = "suspect" if missing or empty else "unknown"
        if limited and state != "suspect":
            state = "incomplete_scan"
        action = (
            "extract_review" if evidence.technology.endswith(" SFX")
            else "msiexec" if evidence.technology == "MSI" else "proton_exe"
        )
        result.append(Plan(
            finding.path, evidence, action, tuple(sorted(companions)), missing,
            tuple(sorted(empty)), state,
        ))
    return tuple(result)
