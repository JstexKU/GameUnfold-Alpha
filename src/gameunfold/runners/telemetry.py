"""Bounded MangoHud CSV analysis; periodic samples are not individual frames."""
import csv
import io
import math
import os
import stat
from itertools import pairwise
from pathlib import Path
from statistics import fmean, median

MAX_BYTES = 4 * 1024**2
MAX_ROWS = 10_000
MAX_FILES = 8
MAX_ENTRIES = 128
PLOT_POINTS = 240
# Bounds reject impossible values, not a claim that a sensor exists.
METRICS = {
    "fps": (0, 100_000),
    "frametime": (0, 100_000),
    "cpu_load": (0, 100),
    "gpu_load": (0, 100),
    "cpu_temp": (-50, 200),
    "gpu_temp": (-50, 200),
    "cpu_power": (0, 10_000),
    "gpu_power": (0, 10_000),
    "ram_used": (0, 100_000),
    "gpu_vram_used": (0, 100_000),
}


def number(value, low, high):
    try:
        result = float(value)
    except (ValueError, TypeError):
        return None
    return result if math.isfinite(result) and low <= result <= high else None


def percentile(sorted_values, fraction):
    index = (len(sorted_values) - 1) * fraction
    first = int(index)
    return sorted_values[first] + (sorted_values[math.ceil(index)] - sorted_values[first]) * (
        index - first
    )


def summarize(values):
    ordered = sorted(values)
    return {
        "count": len(values), "mean": fmean(values), "min": ordered[0], "max": ordered[-1],
        "p01": percentile(ordered, .01), "p50": percentile(ordered, .5),
        "p99": percentile(ordered, .99),
    }


def parse_csv(raw):
    if len(raw) > MAX_BYTES:
        raise ValueError("MangoHud CSV exceeds size limit")
    reader = csv.reader(io.StringIO(raw.decode("utf-8-sig", errors="replace")), strict=True)
    header = None
    for _, row in zip(range(32), reader, strict=False):
        names = [cell.strip().lower() for cell in row]
        if "fps" in names and "frametime" in names:
            if len(names) != len(set(names)) or len(names) > 128:
                raise ValueError("Invalid MangoHud metrics header")
            header = names
            break
    if header is None:
        raise ValueError("MangoHud metrics header not found")
    indices = {name: header.index(name) for name in METRICS if name in header}
    elapsed = header.index("elapsed") if "elapsed" in header else None
    samples = []
    rejected = 0
    limited = False
    for index, row in enumerate(reader):
        if index >= MAX_ROWS:
            limited = True
            break
        if len(row) != len(header):
            rejected += 1
            continue
        values = {name: number(row[pos], *METRICS[name]) for name, pos in indices.items()}
        if not any(value is not None for value in values.values()):
            rejected += 1
            continue
        values["elapsed_s"] = (
            number(row[elapsed], 0, 86_400 * 10**9) if elapsed is not None else None
        )
        if values["elapsed_s"] is not None:
            values["elapsed_s"] /= 10**9
        samples.append(values)
    if not samples:
        raise ValueError("No valid MangoHud samples")
    stats = {}
    for name in indices:
        values = [row[name] for row in samples if row[name] is not None]
        if values:
            stats[name] = summarize(values)
    fps = [row["fps"] for row in samples if row.get("fps") is not None]
    elapsed_values = [row["elapsed_s"] for row in samples]
    timed = all(v is not None for v in elapsed_values) and all(
        a < b for a, b in pairwise(elapsed_values)
    )
    duration = elapsed_values[-1] - elapsed_values[0] if timed else None
    intervals = [b - a for a, b in pairwise(elapsed_values)] if timed else []
    count = len(samples)
    stride = max(1, math.ceil(count / PLOT_POINTS))
    plot = [
        {"x": row["elapsed_s"] if timed else index, **{
            name: row[name] for name in indices
        }}
        for index, row in enumerate(samples) if index % stride == 0 or index == count - 1
    ]
    return {
        "samples": count, "rejected": rejected, "limited": limited,
        "duration_s": duration, "axis": "seconds" if timed else "sample",
        "interval_min_s": min(intervals) if intervals else None,
        "interval_max_s": max(intervals) if intervals else None,
        "interval_median_s": median(intervals) if intervals else None,
        "stats": stats, "plot": plot,
        "below_30_pct": 100 * sum(v < 30 for v in fps) / len(fps) if fps else None,
    }


def read_file(folder_fd, name):
    fd = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=folder_fd)
    try:
        before = os.fstat(fd)
        if not stat.S_ISREG(before.st_mode) or before.st_size > MAX_BYTES:
            raise ValueError("Invalid or oversized MangoHud CSV")
        with os.fdopen(fd, "rb", closefd=False) as handle:
            raw = handle.read(MAX_BYTES + 1)
        after = os.fstat(fd)
        if (before.st_size, before.st_mtime_ns) != (after.st_size, after.st_mtime_ns):
            raise ValueError("MangoHud CSV changed during reading")
        if not raw.endswith(b"\n"):
            raise ValueError("MangoHud CSV may be incomplete")
        return parse_csv(raw)
    finally:
        os.close(fd)


def collect(folder):
    """Return separate recordings and bounded errors; never follow child symlinks."""
    folder = Path(folder)
    fd = os.open(folder, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    records, errors, names = [], [], []
    limited = False
    try:
        with os.scandir(fd) as entries:
            for index, entry in enumerate(entries):
                if index >= MAX_ENTRIES:
                    limited = True
                    break
                if entry.name.lower().endswith(".csv") and not entry.name.lower().endswith(
                    "_summary.csv"
                ):
                    names.append(entry.name)
        limited |= len(names) > MAX_FILES
        for name in sorted(names)[:MAX_FILES]:
            try:
                records.append({"file": name, **read_file(fd, name)})
            except (OSError, ValueError, csv.Error) as error:
                errors.append({"file": name, "error": str(error)[:400]})
    finally:
        os.close(fd)
    return {"records": records, "errors": errors, "limited": limited}
