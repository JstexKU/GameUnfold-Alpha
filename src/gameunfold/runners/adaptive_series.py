"""Conservative repeatability evidence from retained, explicitly saved comparisons."""
import json
from dataclasses import dataclass
from statistics import median

from gameunfold.runners.adaptive import advise, finite, pair
from gameunfold.runners.benchmark import REQUIRED_CONTEXT, RUNNER_EVIDENCE, VARIABLES

MIN_PAIRS = 3
MAX_HISTORY = 30
FIELDS = REQUIRED_CONTEXT + RUNNER_EVIDENCE + VARIABLES + ("launch_files_stable",)


@dataclass(frozen=True)
class Series:
    reason: str
    independent: int = 0
    reused: int = 0
    excluded: int = 0
    candidate: str | None = None
    setting: str | None = None
    fps_gain: float | None = None
    p99_gain: float | None = None


def identity(config):
    if config["launch_files_stable"] is not True:
        raise ValueError("Unconfirmed files")
    if config["gpu"] == "System default":
        raise ValueError("Unknown GPU")
    if any(config[k] is None or config[k] == "" for k in REQUIRED_CONTEXT + RUNNER_EVIDENCE):
        raise ValueError("Unknown context")
    return json.dumps({k: config[k] for k in FIELDS}, sort_keys=True, allow_nan=False)


def evidence(result):
    """Normalize an eligible comparison; never infer missing configuration evidence."""
    try:
        advice = advise(result)
        if advice.reason not in ("retest", "inconclusive"):
            return None
        a, b = (result[side] for side in ("a", "b"))
        ca, cb = a["configuration"], b["configuration"]
        if not isinstance(result["scene"], str) or not result["scene"].strip():
            return None
        if any(ca[k] != cb[k] for k in REQUIRED_CONTEXT):
            return None
        changes = {k for k in VARIABLES if ca[k] != cb[k]}
        if changes != set(result["changes"]):
            return None
        if ca["runner"] == cb["runner"] and any(ca[k] != cb[k] for k in RUNNER_EVIDENCE):
            return None
        for item in (a, b):
            if item["outcome"] != "exit_zero":
                return None
            if not isinstance(item["launch"], str) or not item["launch"]:
                return None
            if not finite(item["duration_s"]) or item["duration_s"] < 30:
                return None
            if type(item["samples"]) is not int or item["samples"] < 100:
                return None
        if a["launch"] == b["launch"]:
            return None
        ids = identity(ca), identity(cb)
        if ids[0] == ids[1]:
            return None
        fps = pair(result, "FPS mean")
        frame = pair(result, "Frame time P99 (ms)")
        if fps is None or frame is None:
            return None
        return ids, (a["launch"], b["launch"]), advice, fps, frame
    except (KeyError, TypeError, ValueError, AttributeError, OverflowError):
        return None


def summarize(reference, history):
    """Require unanimous qualifying pairs and at least six distinct launches.

    Newest-first greedy selection is deliberately conservative, not maximum matching.
    Even overlapping contradictory pairs block a recommendation; no cherry-picking.
    """
    ref = evidence(reference)
    if ref is None:
        return Series("unavailable")
    ids, _, _, _, _ = ref
    used = set()
    independent = reused = excluded = 0
    votes = set()
    observations = []
    setting = None
    # Caller provides newest-first snapshots, including the selected comparison.
    for result in history[:MAX_HISTORY]:
        row = evidence(result)
        if row is None or result["scene"] != reference["scene"]:
            excluded += 1
            continue
        keys, launches, advice, fps, frame = row
        if keys == ids:
            order = (0, 1)
        elif keys == ids[::-1]:
            order = (1, 0)
        else:
            excluded += 1
            continue
        vote = None if advice.candidate is None else order["AB".index(advice.candidate)]
        votes.add(vote)
        if advice.setting is not None:
            setting = advice.setting
        if used.intersection(launches):
            reused += 1
            continue
        used.update(launches)
        independent += 1
        observations.append((vote, fps, frame, order))
    if len(votes) > 1 or None in votes:
        return Series("mixed", independent, reused, excluded)
    if independent < MIN_PAIRS:
        return Series("insufficient", independent, reused, excluded)
    winner = next(iter(votes))
    fps_gains = []
    frame_gains = []
    for _, fps, frame, order in observations:
        new, old = order.index(winner), order.index(1 - winner)
        fps_gains.append(100 * (fps[new] / fps[old] - 1))
        frame_gains.append(100 * (1 - frame[new] / frame[old]))
    return Series("repeatable", independent, reused, excluded, "AB"[winner], setting,
                  median(fps_gains), median(frame_gains))
