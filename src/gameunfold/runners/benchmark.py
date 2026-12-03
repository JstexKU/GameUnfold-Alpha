"""Compare explicitly chosen periodic recordings; no automatic winner or tuning."""
from dataclasses import dataclass

REQUIRED_CONTEXT = (
    "executable", "gpu", "gpu_name", "cpu", "kernel", "gpu_driver", "arguments",
    "executable_sha256", "gpu_module_identity",
)
RUNNER_EVIDENCE = ("proton_sha256", "wine_sha256")
VARIABLES = ("runner", "profile", "effective_mode", "fps_limit", "gamemode", "mangohud",
             "signature")
METRIC_ROWS = (
    ("fps", "mean", "FPS mean"), ("fps", "p01", "FPS P01 (samples)"),
    ("frametime", "mean", "Frame time mean (ms)"),
    ("frametime", "p99", "Frame time P99 (ms)"),
    ("gpu_load", "mean", "GPU load (%)"), ("cpu_load", "mean", "CPU load (%)"),
    ("gpu_temp", "max", "GPU temperature max (°C)"),
    ("cpu_temp", "max", "CPU temperature max (°C)"),
    ("gpu_power", "mean", "GPU power (W)"), ("cpu_power", "mean", "CPU power (W)"),
    ("gpu_vram_used", "max", "VRAM max (reported units)"),
    ("ram_used", "max", "RAM max (reported units)"),
)


@dataclass(frozen=True)
class Comparison:
    scene: str
    issues: tuple[str, ...]
    notes: tuple[str, ...]
    changes: dict
    metrics: tuple[dict, ...]

    @property
    def comparable(self):
        return not self.issues


def inspect(session, record):
    issues = []
    if session["outcome"] != "exit_zero":
        issues.append("process_not_exit_zero")
    data = session["measurements"]
    if data["limited"] or data["errors"] or record["limited"] or record["rejected"]:
        issues.append("incomplete_data")
    span = record["duration_s"]
    if span is None or span < 30 or record["samples"] < 100:
        issues.append("short_or_untimed_recording")
    low = record.get("interval_min_s")
    high = record.get("interval_max_s")
    typical = record.get("interval_median_s")
    if low is None or high is None or typical is None or typical <= 0:
        issues.append("unknown_sample_spacing")
    elif low < typical / 2 or high > typical * 2:
        issues.append("irregular_sample_spacing")
    for name in ("fps", "frametime"):
        stats = record["stats"].get(name)
        if not stats or stats["count"] < .95 * record["samples"]:
            issues.append("missing_" + name)
    return issues


def compare(a, a_index, b, b_index, scene, confirmed):
    scene = scene.strip()
    if len(scene) > 240:
        raise ValueError("Benchmark scene label too long")
    if a["game_key"] != b["game_key"] or a["launch"] == b["launch"]:
        raise ValueError("Select two distinct launches of the same game")
    if (
        not 0 <= a_index < len(a["measurements"]["records"])
        or not 0 <= b_index < len(b["measurements"]["records"])
    ):
        raise ValueError("Select a recording from each launch")
    left = a["measurements"]["records"][a_index]
    right = b["measurements"]["records"][b_index]
    issues = [f"A:{x}" for x in inspect(a, left)] + [f"B:{x}" for x in inspect(b, right)]
    notes = []
    if not confirmed or not scene:
        issues.append("scene_not_confirmed")
    ca, cb = a["configuration"], b["configuration"]
    for field in REQUIRED_CONTEXT:
        va, vb = ca.get(field), cb.get(field)
        if va is None or vb is None or va == "" or vb == "":
            issues.append(f"unknown_context:{field}")
        elif va != vb:
            issues.append(f"different_context:{field}")
    if ca.get("gpu") == "System default" or cb.get("gpu") == "System default":
        issues.append("unknown_selected_gpu")
    for field in VARIABLES:
        if field not in ca or field not in cb:
            issues.append(f"unknown_setting:{field}")
    changes = {field: [ca.get(field), cb.get(field)] for field in VARIABLES
               if ca.get(field) != cb.get(field)}
    for field in RUNNER_EVIDENCE:
        if not ca.get(field) or not cb.get(field):
            issues.append(f"unknown_context:{field}")
    if ca.get("launch_files_stable") is not True or cb.get("launch_files_stable") is not True:
        issues.append("launch_file_stability_unconfirmed")
    if ca.get("runner") == cb.get("runner") and any(
        ca.get(field) != cb.get(field) for field in RUNNER_EVIDENCE
    ):
        changes["runner_content"] = [
            [ca.get(field) for field in RUNNER_EVIDENCE],
            [cb.get(field) for field in RUNNER_EVIDENCE],
        ]
        issues.append("runner_content_changed_at_same_path")
    notes.append("kernel_module_and_entry_file_evidence_not_full_runtime_fingerprint")
    if ca.get("fps_limit") != cb.get("fps_limit"):
        notes.append("different_caps_not_uncapped_throughput")
    if len(changes) > 1:
        notes.append("multiple_settings_changed")
    if left["duration_s"] and right["duration_s"]:
        spans = left["duration_s"], right["duration_s"]
        if max(spans) / min(spans) > 1.2:
            issues.append("different_recording_duration")
        intervals = (spans[0] / max(1, left["samples"] - 1),
                     spans[1] / max(1, right["samples"] - 1))
        if max(intervals) / min(intervals) > 1.2:
            issues.append("different_sample_interval")
    rows = []
    for key, stat, label in METRIC_ROWS:
        values = [record["stats"].get(key, {}) for record in (left, right)]
        pair = [value.get(stat) for value in values]
        valid = all(value is not None for value in pair) and all(
            value.get("count", 0) >= .95 * record["samples"]
            for value, record in zip(values, (left, right), strict=True)
        )
        # Zero/negative power and zero temperature can be unsupported sensors.
        if key.endswith(("_power", "_temp")) and any(v is None or v <= 0 for v in pair):
            valid = False
        delta = pair[1] - pair[0] if valid else None
        percent = 100 * delta / pair[0] if delta is not None and pair[0] != 0 else None
        rows.append({"label": label, "a": pair[0], "b": pair[1],
                     "delta": delta, "percent": percent})
    notes.append("periodic_samples_not_individual_frames")
    notes.append("manual_scene_and_hardware_match_not_proof_of_controlled_benchmark")
    return Comparison(scene, tuple(issues), tuple(notes), changes, tuple(rows))
