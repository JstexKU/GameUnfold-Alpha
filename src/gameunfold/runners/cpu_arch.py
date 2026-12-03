"""Conservative x86-64 architecture checks without executing CPU probes."""
import platform
from pathlib import Path

V3 = frozenset({
    "cx16", "lahf_lm", "popcnt", "ssse3", "sse4_1", "sse4_2",
    "avx", "avx2", "bmi1", "bmi2", "f16c", "fma", "movbe", "xsave",
})


def supports_architecture(architecture, *, machine=None, cpuinfo=None):
    machine = platform.machine() if machine is None else machine
    if machine.lower() not in ("x86_64", "amd64"):
        return False
    if architecture == "x86_64":
        return True
    if architecture != "x86_64_v3":
        return False
    if cpuinfo is None:
        try:
            with Path("/proc/cpuinfo").open(encoding="ascii", errors="replace") as handle:
                cpuinfo = handle.read(4 * 1024**2 + 1)
        except OSError:
            return False
    if len(cpuinfo) > 4 * 1024**2:
        return False
    records = [block for block in cpuinfo.split("\n\n") if block.strip()]
    if not records:
        return False
    for block in records:
        flags = next((set(line.split(":", 1)[1].split()) for line in block.splitlines()
                      if ":" in line and line.split(":", 1)[0].strip() == "flags"), set())
        if not V3 <= flags or not {"pni", "sse3"} & flags or not {"abm", "lzcnt"} & flags:
            return False
    return True
