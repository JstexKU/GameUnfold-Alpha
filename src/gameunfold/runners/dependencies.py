"""Conservative dependency proposals from bounded diagnostic evidence.

A Winetricks history entry is not proof that a component is present or functional.
"""
import re
import shutil
import tempfile
from dataclasses import dataclass
from pathlib import Path

from gameunfold.runners.diagnose import analyze_log, combine, read_log
from gameunfold.runners.prefix import safe_directory

VERBS = frozenset({
    "corefonts", "vcrun2005", "vcrun2008", "vcrun2010", "vcrun2012",
    "vcrun2013", "vcrun2022", "d3dx9", "d3dx10", "d3dx11_43",
    "d3dcompiler_43", "d3dcompiler_47", "xinput", "dotnet48",
})
DLL_RULES = (
    (r"(?:msvcr|msvcp|mfc)80u?\.dll", "vcrun2005"),
    (r"(?:msvcr|msvcp|mfc)90u?\.dll", "vcrun2008"),
    (r"(?:msvcr|msvcp|mfc)100u?\.dll", "vcrun2010"),
    (r"(?:msvcr|msvcp|mfc|atl|vcomp)110u?\.dll", "vcrun2012"),
    (r"(?:msvcr|msvcp|mfc|vcomp)120u?\.dll", "vcrun2013"),
    (r"(?:vcruntime140(?:_1)?|msvcp140(?:_[12])?|concrt140|mfc140u?)\.dll", "vcrun2022"),
    (r"d3dx9_(?:2[4-9]|3[0-9]|4[0-3])\.dll", "d3dx9"),
    (r"d3dx10_(?:3[3-9]|4[0-3])\.dll", "d3dx10"),
    (r"d3dx11_43\.dll", "d3dx11_43"),
    (r"d3dcompiler_43\.dll", "d3dcompiler_43"),
    (r"d3dcompiler_47\.dll", "d3dcompiler_47"),
    (r"xinput1_[123]\.dll", "xinput"),
)
BLOCKERS = frozenset({"disk", "permission", "prefix", "runtime", "runner", "gpu", "lock"})


@dataclass(frozen=True)
class Proposal:
    verb: str
    evidence: tuple[str, ...]
    recorded: bool


@dataclass(frozen=True)
class Review:
    proposals: tuple[Proposal, ...]
    unresolved: tuple[str, ...]
    blockers: tuple[str, ...]
    dotnet: bool
    limited: bool
    outcome: str


def recorded_verbs(prefix):
    prefix = Path(prefix)
    result = set()
    limited = False
    if prefix.is_symlink():
        return frozenset(), True
    for base in (prefix, prefix / "pfx"):
        if base.is_symlink():
            # UMU setup_pfx creates pfx -> "." for a native Wine prefix.
            # This exact alias duplicates the already scanned root; never
            # follow it or accept arbitrary links to other directories.
            try:
                limited |= base.readlink() != Path(".")
            except OSError:
                limited = True
            continue
        path = base / "winetricks.log"
        if not path.exists() and not path.is_symlink():
            continue
        try:
            text, truncated = read_log(path)
        except (OSError, ValueError):
            limited = True
            continue
        limited |= truncated
        result.update(line.strip() for line in text.splitlines() if line.strip() in VERBS)
    return frozenset(result), limited


def review(diagnosis, history=(), history_limited=False):
    evidence = {}
    unresolved = set()
    codes = {finding.code for finding in diagnosis.findings}
    for finding in diagnosis.findings:
        if finding.code != "missing_dll":
            continue
        dll = finding.detail.lower()
        verb = next((v for pattern, v in DLL_RULES if re.fullmatch(pattern, dll)), None)
        if verb:
            evidence.setdefault(verb, set()).add(dll)
        else:
            unresolved.add(dll)
    for code, verb in (("vc2022", "vcrun2022"), ("d3dx9", "d3dx9")):
        if code in codes and verb not in evidence and "missing_dll" not in codes:
            evidence[verb] = {code}
    return Review(
        tuple(Proposal(v, tuple(sorted(names)), v in history)
              for v, names in sorted(evidence.items())),
        tuple(sorted(unresolved)), tuple(sorted(BLOCKERS & codes)),
        "dotnet" in codes, diagnosis.truncated or history_limited, diagnosis.outcome,
    )


def game_review(game, prefix, log_root):
    if not game.last_log:
        raise ValueError("No recorded primary game launch")
    path = Path(game.last_log)
    root = Path(log_root).resolve(strict=True)
    if path.is_symlink() or not path.resolve(strict=True).is_relative_to(root):
        raise ValueError("Game log is outside the managed log directory")
    diagnosis = analyze_log(path, infer_exit=True)
    debug = path.with_suffix(".proton")
    limited = False
    if debug.is_dir() and not debug.is_symlink():
        candidates = sorted(debug.glob("steam-*.log"))
        limited = len(candidates) > 3
        for candidate in candidates[:3]:
            try:
                diagnosis = combine(diagnosis, analyze_log(candidate))
            except (OSError, ValueError):
                limited = True
    history, history_limited = recorded_verbs(prefix)
    return review(diagnosis, history, history_limited or limited)


# Names written by the upstream Winetricks corefonts verb.
COREFONT_FILES = frozenset({
    "andalemo.ttf", "arial.ttf", "arialbd.ttf", "arialbi.ttf", "ariali.ttf", "ariblk.ttf",
    "comic.ttf", "comicbd.ttf", "cour.ttf", "courbd.ttf", "courbi.ttf", "couri.ttf",
    "georgia.ttf", "georgiab.ttf", "georgiai.ttf", "georgiaz.ttf", "impact.ttf",
    "times.ttf", "timesbd.ttf", "timesbi.ttf", "timesi.ttf",
    "trebuc.ttf", "trebucbd.ttf", "trebucbi.ttf", "trebucit.ttf",
    "verdana.ttf", "verdanab.ttf", "verdanai.ttf", "verdanaz.ttf", "webdings.ttf",
})


def corefont_links(prefix, runner):
    """Find only known Proton font links; reject links to unrelated data."""
    prefix = Path(prefix)
    runner = Path(runner).resolve(strict=True)
    allowed = (runner / "files/share/fonts", runner / "files/share/wine/fonts")
    links = []
    for base in (prefix, prefix / "pfx"):
        if base.is_symlink():
            if base != prefix and base.readlink() == Path("."):
                continue
            raise ValueError("Unsafe Wine prefix link for corefonts")
        for folder in (base, base / "drive_c", base / "drive_c/windows"):
            safe_directory(folder)
        for name in ("Fonts", "fonts"):
            fonts = base / "drive_c/windows" / name
            safe_directory(fonts)
            if not fonts.is_dir():
                continue
            for path in fonts.iterdir():
                if path.name.casefold() not in COREFONT_FILES or not path.is_symlink():
                    continue
                target = path.resolve(strict=True)
                if not target.is_file() or not any(target.is_relative_to(p) for p in allowed):
                    raise ValueError(f"Unsafe corefonts link: {path}")
                if target.stat().st_size > 64 * 1024 * 1024:
                    raise ValueError(f"Oversized corefonts link: {path}")
                links.append((path, target, path.readlink()))
    return links


def privatize_corefonts(links):
    """Materialize local copies before Winetricks can overwrite shared Proton fonts."""
    for path, target, original in links:
        with tempfile.TemporaryDirectory(prefix=".corefonts-", dir=path.parent) as folder:
            staged = Path(folder) / "font"
            shutil.copyfile(target, staged)
            staged.chmod(0o600)
            if not path.is_symlink() or path.readlink() != original:
                raise ValueError("Corefonts link changed during preparation")
            staged.replace(path)


def prepare_dependencies(manager, runner, verbs):
    """Called under the launch manager lock; never migrate or initialize a prefix."""
    if not verbs or len(verbs) != len(set(verbs)) or any(v not in VERBS for v in verbs):
        raise ValueError("Unsupported dependency selection")
    manager.check()
    if not manager.path.is_dir():
        raise ValueError("Initialize the game prefix before installing dependencies")
    if manager.last_runner() != str(Path(runner).resolve(strict=True)):
        raise ValueError("Launch with the selected Proton before installing dependencies")
    links = corefont_links(manager.path, runner) if "corefonts" in verbs else []
    snapshot = manager.backup()
    privatize_corefonts(links)
    return snapshot
