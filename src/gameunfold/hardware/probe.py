import os
import platform
import re
import shlex
import subprocess
from dataclasses import dataclass, replace
from pathlib import Path

from gameunfold.hardware.diagnostics import normalize_pci, parse_nvidia, run

VENDORS = {"0x8086": "Intel", "0x1002": "AMD", "0x10de": "NVIDIA"}


@dataclass(frozen=True)
class GPU:
    pci: str
    vendor: str
    device_id: str
    name: str
    kind: str
    driver: str | None
    vram_bytes: int | None
    boot_vga: bool | None
    gtt_bytes: int | None = None


@dataclass(frozen=True)
class Hardware:
    cpu: str | None
    physical_cores: int | None
    logical_cpus: int | None
    memory_total: int | None
    memory_available: int | None
    distro: str | None
    kernel: str
    session: str | None
    desktop: str | None
    gpus: tuple[GPU, ...]


def read(path: Path) -> str:
    try:
        return path.read_text(errors="replace").strip()
    except OSError:
        return ""


def integer(value: str) -> int | None:
    try:
        return int(value)
    except ValueError:
        return None


def classify(vendor: str, name: str) -> str:
    # Model names are heuristics. Boot VGA is not evidence of GPU type.
    name = name.lower()
    if vendor == "NVIDIA" and re.search(r"\b(geforce|quadro|rtx|tesla)\b", name):
        return "discrete"
    if vendor == "AMD":
        if re.search(r"\bradeon\s+[46789]\d0m\b", name):
            return "integrated"
        if re.search(r"\b(raphael|phoenix|hawk point|rembrandt|cezanne|raven|renoir)\b", name):
            return "integrated"
        if re.search(r"\bradeon\s+rx\s+\d", name):
            return "discrete"
    if vendor == "Intel":
        if re.search(r"\barc\s+(?:a|b)\d{3}\b", name):
            return "discrete"
        if re.search(r"\b(?:uhd graphics|hd graphics|iris xe graphics|iris plus)\b", name):
            return "integrated"
    return "unknown"


def pci_names() -> dict[str, str]:
    try:
        result = subprocess.run(
            ["lspci", "-Dnn"], capture_output=True, text=True, errors="replace",
            timeout=3, check=False, env={**os.environ, "LC_ALL": "C"},
        )
    except (OSError, subprocess.TimeoutExpired):
        return {}
    if result.returncode:
        return {}
    names = {}
    for line in result.stdout.splitlines():
        parts = line.split(maxsplit=1)
        if len(parts) == 2 and "]: " in parts[1]:
            names[parts[0].lower()] = parts[1].split("]: ", 1)[1]
    return names


def detect_gpus(sys_root: Path, names: dict[str, str]) -> tuple[GPU, ...]:
    result = []
    for dev in sorted((sys_root / "bus/pci/devices").glob("*")):
        if not read(dev / "class").lower().startswith("0x03"):
            continue
        vendor_id = read(dev / "vendor").lower()
        vendor = VENDORS.get(vendor_id, vendor_id or "Unknown")
        device_id = read(dev / "device")
        name = names.get(dev.name.lower(), f"{vendor} {device_id}".strip())
        driver_path = dev / "driver"
        driver = driver_path.resolve().name if driver_path.is_symlink() else None
        vram = integer(read(dev / "mem_info_vram_total"))
        gtt = integer(read(dev / "mem_info_gtt_total")) if driver == "amdgpu" else None
        boot = read(dev / "boot_vga")
        result.append(GPU(
            dev.name, vendor, device_id, name, classify(vendor, name), driver,
            vram if vram is not None and vram > 0 else None,
            {"1": True, "0": False}.get(boot),
            gtt if gtt is not None and gtt > 0 else None,
        ))
    return tuple(result)


def detect_cpu(proc_root: Path, sys_root: Path):
    records = []
    for block in read(proc_root / "cpuinfo").split("\n\n"):
        fields = {}
        for line in block.splitlines():
            if ":" in line:
                key, value = line.split(":", 1)
                fields[key.strip()] = value.strip()
        if fields:
            records.append(fields)
    model = next((r["model name"] for r in records if r.get("model name")), None)
    if model is None:
        model = next((r["Hardware"] for r in records if r.get("Hardware")), None)
    processors = [r for r in records if "processor" in r]
    logical = len(processors) or None
    cores = set()
    complete = bool(processors)
    for record in processors:
        package, core = record.get("physical id"), record.get("core id")
        if package is None or core is None:
            cpu_id = record["processor"]
            if not cpu_id.isdecimal():
                complete = False
                break
            topology = sys_root / "devices/system/cpu" / f"cpu{cpu_id}" / "topology"
            package = read(topology / "physical_package_id")
            core = read(topology / "core_id")
        if integer(package) is None or integer(core) is None:
            complete = False
            break
        if int(package) < 0 or int(core) < 0:
            complete = False
            break
        cores.add((package, core))
    return model, len(cores) if complete else None, logical


def detect_memory(proc_root: Path):
    values = {}
    for line in read(proc_root / "meminfo").splitlines():
        parts = line.split()
        if len(parts) == 3 and parts[2] == "kB":
            value = integer(parts[1])
            if value is not None and value >= 0:
                values[parts[0].rstrip(":")] = value * 1024
    return values.get("MemTotal"), values.get("MemAvailable")


def distro_name(path: Path):
    for line in read(path).splitlines():
        if line.startswith("PRETTY_NAME="):
            try:
                return " ".join(shlex.split(line.split("=", 1)[1])) or None
            except ValueError:
                return None
    return None


def discover(
    proc_root: Path = Path("/proc"), sys_root: Path = Path("/sys"),
    os_release: Path = Path("/etc/os-release"), names: dict[str, str] | None = None,
) -> Hardware:
    cpu, cores, logical = detect_cpu(proc_root, sys_root)
    total, available = detect_memory(proc_root)
    return Hardware(
        cpu, cores, logical, total, available, distro_name(os_release),
        platform.release(), os.environ.get("XDG_SESSION_TYPE"),
        os.environ.get("XDG_CURRENT_DESKTOP"),
        detect_gpus(sys_root, pci_names() if names is None else names),
    )


def with_nvidia_vram(data: Hardware) -> Hardware:
    """Enrich a background hardware snapshot, preserving PCI identity and kernel values."""
    if not any(gpu.vendor == "NVIDIA" and gpu.vram_bytes is None for gpu in data.gpus):
        return data
    result = run([
        "nvidia-smi", "--query-gpu=pci.bus_id,name,driver_version,memory.total",
        "--format=csv,noheader,nounits",
    ], timeout=3)
    if result.status != "ok":
        return data
    readings = {}
    for device in parse_nvidia(result.output):
        readings.setdefault(device.pci, []).append(device.memory_mib)
    gpus = []
    for gpu in data.gpus:
        values = readings.get(normalize_pci(gpu.pci), ())
        if (gpu.vendor == "NVIDIA" and gpu.vram_bytes is None
                and len(values) == 1 and values[0] is not None):
            gpu = replace(gpu, vram_bytes=values[0] * 1024**2)
        gpus.append(gpu)
    return replace(data, gpus=tuple(gpus))
