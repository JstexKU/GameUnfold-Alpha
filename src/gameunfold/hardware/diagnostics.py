"""Bounded, read-only diagnostics of installed graphics tools."""
import csv
import os
import re
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path

from gameunfold.hardware.readiness import FeatureCheck, discover_readiness
from gameunfold.hardware.sandbox import is_flatpak
from gameunfold.runners.umu import resolve_umu


@dataclass(frozen=True)
class CommandResult:
    status: str
    output: str = ""


@dataclass(frozen=True)
class NvidiaDevice:
    pci: str
    name: str
    driver: str
    memory_mib: int | None


@dataclass(frozen=True)
class VulkanDevice:
    name: str
    api: str | None
    kind: str | None
    driver: str | None


@dataclass(frozen=True)
class Diagnostics:
    nvidia: CommandResult
    nvidia_devices: tuple[NvidiaDevice, ...]
    vulkan: CommandResult
    vulkan_instance: str | None
    vulkan_devices: tuple[VulkanDevice, ...]
    opengl: CommandResult
    libraries_32: tuple[str, ...]
    tools: dict[str, str | None]
    readiness: tuple[FeatureCheck, ...] = ()


def run(args: list[str], timeout: float = 8) -> CommandResult:
    executable = shutil.which(args[0])
    if executable is None:
        return CommandResult("missing")
    try:
        result = subprocess.run(
            [executable, *args[1:]], capture_output=True, text=True,
            errors="replace", timeout=timeout, check=False,
            env={**os.environ, "LC_ALL": "C"},
        )
    except subprocess.TimeoutExpired:
        return CommandResult("timeout")
    except OSError as error:
        return CommandResult("error", str(error))
    if result.returncode:
        return CommandResult("error", (result.stderr or result.stdout)[-3000:])
    return CommandResult("ok", result.stdout)


def normalize_pci(value: str) -> str:
    value = value.strip().lower()
    match = re.fullmatch(r"([0-9a-f]{4,8}):([0-9a-f]{2}):([0-9a-f]{2})\.([0-7])", value)
    if not match:
        return value
    domain, bus, device, function = match.groups()
    return f"{int(domain, 16):04x}:{bus}:{device}.{function}"


def parse_nvidia(output: str) -> tuple[NvidiaDevice, ...]:
    devices = []
    for row in csv.reader(output.splitlines(), skipinitialspace=True):
        if len(row) != 4:
            continue
        pci, name, driver, memory = (part.strip() for part in row)
        mib = int(memory) if memory.isdecimal() and int(memory) > 0 else None
        devices.append(NvidiaDevice(normalize_pci(pci), name, driver, mib))
    return tuple(devices)


def parse_vulkan(output: str) -> tuple[str | None, tuple[VulkanDevice, ...]]:
    version = re.search(r"Vulkan Instance Version:\s*(\S+)", output)
    devices = []
    for section in re.split(r"(?m)^\s*GPU\d+:\s*$", output)[1:]:
        fields = dict(re.findall(r"(?m)^\s*(\w+)\s*=\s*(.*?)\s*$", section))
        if fields.get("deviceName"):
            devices.append(VulkanDevice(
                fields["deviceName"], fields.get("apiVersion"),
                fields.get("deviceType"), fields.get("driverName"),
            ))
    return version.group(1) if version else None, tuple(devices)


def libraries_32(roots: tuple[Path, ...]) -> tuple[str, ...]:
    found = []
    for name in ("libvulkan.so.1", "libGL.so.1", "libGLX.so.0", "libEGL.so.1"):
        for root in roots:
            try:
                with (root / name).open("rb") as handle:
                    header = handle.read(5)
            except OSError:
                continue
            if header == b"\x7fELF\x01":
                found.append(name)
                break
    return tuple(found)


def graphics_library_roots() -> tuple[Path, ...]:
    roots = tuple(map(Path, (
        "/usr/lib32", "/usr/lib/i386-linux-gnu", "/lib/i386-linux-gnu",
        "/usr/lib", "/lib",
    )))
    if is_flatpak():
        compat = Path("/app/lib/i386-linux-gnu")
        roots += (compat, *sorted((compat / "GL").glob("*/lib")))
    return roots


def discover_diagnostics() -> Diagnostics:
    nvidia = run([
        "nvidia-smi", "--query-gpu=pci.bus_id,name,driver_version,memory.total",
        "--format=csv,noheader,nounits",
    ])
    vulkan = run(["vulkaninfo", "--summary"])
    opengl = run(["glxinfo", "-B"])
    instance, devices = parse_vulkan(vulkan.output) if vulkan.status == "ok" else (None, ())
    tools = {
        name: resolve_umu() if name == "umu-run" else shutil.which(name)
        for name in (
            "umu-run", "wine", "winetricks", "mangohud",
            "gamemoderun", "gamescope", "prime-run", "switcherooctl",
        )
    }
    return Diagnostics(
        nvidia, parse_nvidia(nvidia.output) if nvidia.status == "ok" else (),
        vulkan, instance, devices, opengl,
        libraries_32(graphics_library_roots()),
        tools, discover_readiness(),
    )
