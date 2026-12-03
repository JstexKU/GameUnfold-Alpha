"""Read-only, best-effort GPU evidence scoped to a supervised launch."""
import csv
import json
import logging
import math
import os
import re
import time
from collections import deque
from dataclasses import asdict, dataclass, replace
from pathlib import Path
from threading import Event, Thread

from gameunfold.hardware.diagnostics import normalize_pci, run
from gameunfold.hardware.probe import GPU, read

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class Process:
    pid: int
    parent: int
    session: int
    start: int


@dataclass(frozen=True)
class Metrics:
    pci: str
    name: str
    load: int | None = None
    used_mib: int | None = None
    total_mib: int | None = None
    temperature: float | None = None


@dataclass(frozen=True)
class Evidence:
    pci: str
    pid: int
    source: str


@dataclass(frozen=True)
class Sample:
    timestamp: float
    metrics: tuple[Metrics, ...]
    evidence: tuple[Evidence, ...]
    status: str
    nvidia_status: str


def process_stat(path: Path) -> Process | None:
    raw = read(path / "stat")
    try:
        # comm can contain spaces and closing parentheses.
        fields = raw[raw.rindex(")") + 1:].split()
        return Process(int(path.name), int(fields[1]), int(fields[3]), int(fields[19]))
    except (ValueError, IndexError):
        return None


def session_processes(proc: Path, root: Process) -> dict[int, Process]:
    processes = {}
    for entry in proc.iterdir():
        if entry.name.isdecimal():
            item = process_stat(entry)
            if item is not None:
                processes[item.pid] = item
    if processes.get(root.pid) != root:
        return {}
    # Include descendants even if a runtime creates a different process session.
    matched = {p.pid: p for p in processes.values()
               if p.session == root.pid and p.start >= root.start}
    matched[root.pid] = root
    children = {}
    for p in processes.values():
        if p.start >= root.start:
            children.setdefault(p.parent, []).append(p)
    queue = list(matched)
    while queue:
        parent = queue.pop()
        for child in children.get(parent, ()):
            if child.pid not in matched and child.start >= matched[parent].start:
                matched[child.pid] = child
                queue.append(child.pid)
    return matched


def number(value: str) -> int | None:
    value = value.strip()
    return int(value) if value.isdecimal() else None


def temperature_number(value: str) -> float | None:
    """Accept finite decimal Celsius readings, including fractional NVIDIA values."""
    value = value.strip()
    if not re.fullmatch(r"[+-]?[0-9]+(?:\.[0-9]+)?", value):
        return None
    reading = float(value)
    return reading if math.isfinite(reading) else None


def nvidia_metrics(output: str):
    indices, metrics = {}, []
    for row in csv.reader(output.splitlines(), skipinitialspace=True):
        if len(row) != 7:
            continue
        index, pci, name, load, used, total, temp = (field.strip() for field in row)
        pci = normalize_pci(pci)
        if not index.isdecimal() or not re.fullmatch(
            r"[0-9a-f]{4,8}:[0-9a-f]{2}:[0-9a-f]{2}\.[0-7]", pci,
        ):
            continue
        indices[int(index)] = pci
        metrics.append(Metrics(
            pci, name, number(load), number(used), number(total), temperature_number(temp),
        ))
    return indices, tuple(metrics)


def nvidia_evidence(output: str, indices, processes) -> set[Evidence]:
    found = set()
    for line in output.splitlines():
        fields = line.split()
        if len(fields) < 3 or not fields[0].isdecimal() or not fields[1].isdecimal():
            continue
        index, pid = int(fields[0]), int(fields[1])
        if "G" in fields[2].split("+") and index in indices and pid in processes:
            found.add(Evidence(indices[index], pid, "nvidia-graphics-context"))
    return found


def drm_evidence(proc: Path, processes, known_pci) -> set[Evidence]:
    found = set()
    for pid in processes:
        folder = proc / str(pid) / "fdinfo"
        try:
            entries = list(folder.iterdir())[:512]
        except OSError:
            continue
        for entry in entries:
            fields = {
                key.strip(): value.strip()
                for line in read(entry).splitlines()
                if ":" in line
                for key, value in (line.split(":", 1),)
            }
            pci = normalize_pci(fields.get("drm-pdev", ""))
            if pci not in known_pci:
                continue
            # A render/gfx engine counter proves activity, not just an open GPU fd.
            for key, value in fields.items():
                if re.fullmatch(r"drm-engine-(?:render|gfx|graphics)(?:[0-9_-]*)", key):
                    match = re.fullmatch(r"(\d+)\s+ns", value)
                    if match and int(match.group(1)) > 0:
                        found.add(Evidence(pci, pid, "drm-render-counter"))
                        break
    return found


def sysfs_metrics(gpu: GPU, root: Path) -> Metrics:
    path = root / "bus/pci/devices" / gpu.pci
    used = number(read(path / "mem_info_vram_used"))
    total = number(read(path / "mem_info_vram_total"))
    temp = None
    for hwmon in sorted((path / "hwmon").glob("hwmon*")):
        value = number(read(hwmon / "temp1_input"))
        if value is not None:
            temp = value / 1000
            break
    return Metrics(
        gpu.pci, gpu.name, number(read(path / "gpu_busy_percent")),
        used // 1024**2 if used is not None else None,
        total // 1024**2 if total is not None else None, temp,
    )


def verdict(expected: str | None, observed) -> str:
    if not observed:
        return "unknown"
    if expected is None:
        return "observed"
    if expected in observed:
        return "multiple" if len(observed) > 1 else "matched"
    return "other"


def sample(root: Process, gpus: tuple[GPU, ...], expected: str | None,
           proc=Path("/proc"), sys=Path("/sys")) -> Sample:
    before = session_processes(proc, root)
    known = {g.pci for g in gpus}
    metrics = {g.pci: sysfs_metrics(g, sys) for g in gpus}
    evidence = set()
    status = "not-applicable"
    if any(g.vendor == "NVIDIA" for g in gpus):
        query = run([
            "nvidia-smi",
            ("--query-gpu=index,pci.bus_id,name,utilization.gpu,"
             "memory.used,memory.total,temperature.gpu"),
            "--format=csv,noheader,nounits",
        ], timeout=3)
        status = query.status
        if query.status == "ok":
            indices, readings = nvidia_metrics(query.output)
            for reading in readings:
                if reading.pci not in known:
                    continue
                fallback = metrics[reading.pci]
                missing = {
                    key: getattr(fallback, key)
                    for key in ("load", "used_mib", "total_mib", "temperature")
                    if getattr(reading, key) is None
                }
                metrics[reading.pci] = replace(reading, **missing)
            pmon = run(["nvidia-smi", "pmon", "-c", "1", "-s", "u"], timeout=4)
            status = pmon.status
            if pmon.status == "ok":
                evidence.update(nvidia_evidence(pmon.output, indices, before))
    evidence.update(drm_evidence(proc, before, known))
    after = session_processes(proc, root)
    # Ignore evidence for vanished/reused PIDs and unmapped devices.
    evidence = {e for e in evidence if e.pci in known and e.pid in after
                and before[e.pid].start == after[e.pid].start}
    ordered = tuple(sorted(evidence, key=lambda e: (e.pci, e.pid, e.source)))
    return Sample(
        time.time(), tuple(metrics.values()), ordered,
        verdict(expected, {e.pci for e in ordered}), status,
    )


class Monitor:
    """Bounded recent history plus peaks across the whole supervised session."""

    def __init__(self, pid, gpus, expected, report: Path, publish):
        self.root = process_stat(Path("/proc") / str(pid))
        self.gpus = gpus
        self.expected = expected
        self.report = report
        self.publish = publish
        self.stop = Event()
        self.history = deque(maxlen=120)
        self.peaks = {}
        self.observed = set()
        self.samples = 0
        self.error = None
        self.thread = Thread(target=self.loop, name="gpu-monitor", daemon=True)

    def start(self):
        self.thread.start()

    def add(self, item: Sample):
        self.history.append(item)
        self.samples += 1
        self.observed.update(e.pci for e in item.evidence)
        for metrics in item.metrics:
            peaks = self.peaks.setdefault(metrics.pci, {})
            for key in ("load", "used_mib", "temperature"):
                value = getattr(metrics, key)
                if value is not None:
                    peaks[key] = max(peaks.get(key, value), value)

    def loop(self):
        if self.root is None:
            self.error = "Launch process already unavailable"
            return
        while not self.stop.is_set():
            try:
                item = sample(self.root, self.gpus, self.expected)
                if self.stop.is_set():
                    break
                self.add(item)
                self.publish(self.summary())
            except (OSError, ValueError, RuntimeError) as error:
                self.error = str(error)
                logger.exception("GPU sampling failed")
                break
            self.stop.wait(2)

    def summary(self):
        return {
            "expected": self.expected, "observed": sorted(self.observed),
            "status": verdict(self.expected, self.observed),
            "samples": self.samples, "peaks": {k: dict(v) for k, v in self.peaks.items()},
            "latest": asdict(self.history[-1]) if self.history else None,
            "error": self.error,
        }

    def finish(self):
        self.stop.set()
        self.thread.join()
        report = {**self.summary(), "history": [asdict(item) for item in self.history]}
        self.report.parent.mkdir(parents=True, exist_ok=True)
        fd = os.open(self.report, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(report, handle, indent=2, ensure_ascii=False)
        return report
