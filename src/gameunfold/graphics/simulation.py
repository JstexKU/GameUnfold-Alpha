"""Synthetic fixtures, never a source of actual launch configuration."""
from gameunfold.hardware.probe import GPU


def gpu(pci, vendor, name, kind, driver, boot=False):
    return GPU(pci, vendor, "synthetic", name, kind, driver, None, boot)


INTEL = gpu("0000:00:02.0", "Intel", "Intel Iris Xe", "integrated", "i915", True)
AMD = gpu("0000:04:00.0", "AMD", "AMD Radeon 780M", "integrated", "amdgpu", True)
NVIDIA = gpu("0000:01:00.0", "NVIDIA", "NVIDIA RTX 4060", "discrete", "nvidia")
RADEON = gpu("0000:03:00.0", "AMD", "AMD Radeon RX 7700S", "discrete", "amdgpu")
ARC = gpu("0000:02:00.0", "Intel", "Intel Arc A770", "discrete", "xe")
NVIDIA2 = gpu("0000:05:00.0", "NVIDIA", "NVIDIA RTX 5070", "discrete", "nvidia")
UNKNOWN = gpu("0000:06:00.0", "Unknown", "Unknown display", "unknown", None)

SCENARIOS = {
    "intel_nvidia": (INTEL, NVIDIA),
    "amd_nvidia": (AMD, NVIDIA),
    "amd_amd": (AMD, RADEON),
    "intel_arc": (INTEL, ARC),
    "igpu": (AMD,),
    "dual_discrete": (NVIDIA, RADEON),
    "dual_nvidia": (NVIDIA, NVIDIA2),
    "unknown": (UNKNOWN,),
}
