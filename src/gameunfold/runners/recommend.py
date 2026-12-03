"""Rank installed Proton candidates without changing settings or running software."""
import json
from dataclasses import dataclass
from pathlib import Path
from types import SimpleNamespace

from gameunfold.graphics.selection import plan_gpu
from gameunfold.library.local import parse_arguments
from gameunfold.runners.proton import Proton, valid_proton


@dataclass(frozen=True)
class Choice:
    name: str
    path: Path
    score: int
    reason: str
    observation: int | None = None


@dataclass(frozen=True)
class Recommendation:
    choices: tuple[Choice, ...]
    gpu: str | None
    blocked: str | None
    community_tier: str | None


def recommend(game, runners, observations, gpus, preference="auto", default="", summary=None,
              profile=""):
    gpu = plan_gpu(tuple(gpus), game.gpu or preference)
    tier = summary.get("tier") if summary else None
    if gpu.method == "blocked":
        return Recommendation((), None, gpu.reason, tier)
    pci = gpu.gpu.pci if gpu.gpu else None
    arguments = list(parse_arguments(game.arguments))
    latest = {}
    # Match the selected GPU PCI address, executable and launch flags.
    # System-default GPU is unknown; never promote its past runs as matching hardware.
    if pci is not None:
        for obs in sorted(observations, key=lambda row: row["id"], reverse=True):
            if (
                obs["executable"] != game.executable or obs["gpu"] != pci
                or obs.get("profile", "") != profile
                or bool(obs["gamemode"]) != game.gamemode
                or bool(obs["mangohud"]) != game.mangohud
            ):
                continue
            try:
                if json.loads(obs["arguments"]) != arguments:
                    continue
            except (TypeError, ValueError):
                continue
            if obs["verdict"] == "unconfirmed" and obs["outcome"] != "failure":
                continue
            latest.setdefault(obs["runner"], obs)
    result = []
    seen = set()
    for runner in runners:
        try:
            path = runner.path.resolve(strict=True)
            if path in seen or not valid_proton(path):
                continue
        except (OSError, RuntimeError):
            continue
        seen.add(path)
        current = str(path) == (game.runner or default)
        score = 20 if current else 10 if str(path) == default else 0
        reason = "current" if current else "default" if str(path) == default else "untested"
        obs = latest.get(str(path))
        if obs:
            if obs["verdict"] == "works":
                score += 100
                reason = "confirmed"
            elif obs["verdict"] == "fails":
                score -= 100
                reason = "reported_failure"
            else:
                score -= 40
                reason = "process_failure"
        result.append(Choice(runner.name, path, score, reason, obs["id"] if obs else None))
    result.sort(key=lambda c: (-c.score, c.name.casefold(), str(c.path)))
    return Recommendation(tuple(result), pci, None, tier)


def recommend_new(runners, gpus, preference="auto", default=""):
    """Conservative initial choice: no game-specific evidence exists yet."""
    candidates = list(runners)
    if default and Path(default).is_absolute():
        try:
            path = Path(default).resolve(strict=True)
            if valid_proton(path) and not any(item.path == path for item in candidates):
                candidates.append(Proton(path.name, path, "explicit"))
            default = str(path)
        except (OSError, RuntimeError):
            pass
    game = SimpleNamespace(
        gpu="", runner="", arguments="", executable="", gamemode=False, mangohud=False,
    )
    return recommend(game, candidates, (), gpus, preference, default)
