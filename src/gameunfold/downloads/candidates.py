"""Conservative, explainable ranking of Windows launch candidates."""
import re
from dataclasses import dataclass
from pathlib import PurePosixPath

HELPERS = re.compile(
    r"^(?:unitycrashhandler(?:32|64)?|crashreportclient|crashpad_handler|"
    r"epicwebhelper|unrealcefsubprocess|steamwebhelper|"
    r"beservice(?:_x64)?|battleye(?:launcher)?|"
    r"easyanticheat(?:_eos)?(?:_setup)?|"
    r"vc_redist.*|vcredist.*|dxsetup|"
    r"unins\d*|uninstall(?:er)?|"
    r"ue[45]?prereqsetup.*|dotnet.*|"
    r"oalinst|physx.*|setup|"
    r"ue4editor(?:-cmd)?|unrealeditor(?:-cmd)?)$", re.I,
)
HELPER_DIRS = {
    "_commonredist", "_redist", "redist", "redistributables",
    "prerequisites", "directx", "dotnet", "easyanticheat", "battleye",
}
SHIPPING = re.compile(r"^(.+)-win(?:32|64)-shipping$", re.I)


@dataclass(frozen=True)
class Candidate:
    path: str
    architecture: str
    engine: str
    score: int
    reasons: tuple[str, ...]


def is_helper(path):
    p = PurePosixPath(path)
    return bool(HELPERS.fullmatch(p.stem) or
                any(part.casefold() in HELPER_DIRS for part in p.parts[:-1]))


def rank(findings, inventory):
    """Inventory contains only observed non-symlink regular file paths."""
    paths = {str(PurePosixPath(p)).casefold() for p in inventory}
    shipping = {}
    for item in findings:
        p = PurePosixPath(item.path)
        match = SHIPPING.fullmatch(p.stem)
        if item.kind == "windows" and match and not is_helper(item.path):
            shipping.setdefault(match[1].casefold(), []).append(p)
    output = []
    for item in findings:
        if item.kind != "windows" or is_helper(item.path):
            continue
        p = PurePosixPath(item.path)
        stem = p.stem.casefold()
        parent = p.parent
        score = item.score
        engine = "unknown"
        reasons = ["windows_pe"]
        if str(parent / (p.stem + "_Data") / "globalgamemanagers").casefold() in paths or (
            str(parent / "UnityPlayer.dll").casefold() in paths and
            any(str(parent / (p.stem + "_Data") / name).casefold() in paths
                for name in ("boot.config", "globalgamemanagers", "resources.assets"))
        ):
            engine = "Unity"
            score += 35
            reasons.append("unity_data")
        match = SHIPPING.fullmatch(p.stem)
        if match and "binaries" in {part.casefold() for part in p.parts[:-1]}:
            engine = "Unreal"
            score += 15
            reasons.append("unreal_shipping")
        elif any(
            candidate.is_relative_to(parent) for candidate in shipping.get(stem, ())
        ):
            engine = "Unreal"
            score += 40
            reasons.append("unreal_bootstrap")
        if str(parent / "data.win").casefold() in paths:
            if engine == "unknown":
                engine = "GameMaker"
                score += 10
                reasons.append("gamemaker_data")
        if str(p.with_suffix(".pck")).casefold() in paths:
            if engine == "unknown":
                engine = "Godot"
                score += 25
                reasons.append("godot_pack")
        if "launcher" in stem or stem.endswith("config") or stem.endswith("settings"):
            score -= 15
            reasons.append("possible_launcher")
        if item.size >= 1024**2:
            score += 3
            reasons.append("size_hint")
        output.append(Candidate(item.path, item.detail, engine, score, tuple(reasons)))
    return tuple(sorted(output, key=lambda item: (-item.score, item.path.casefold(), item.path)))


def suggested_candidate(candidates, *, limited=False):
    """Return a strong, unambiguous candidate or leave the choice to the user."""
    if limited or not candidates:
        return None
    first = candidates[0]
    structural = {"unity_data", "unreal_bootstrap", "unreal_shipping", "godot_pack"}
    if not structural.intersection(first.reasons) or "possible_launcher" in first.reasons:
        return None
    if len(candidates) > 1 and first.score - candidates[1].score < 20:
        return None
    return first
