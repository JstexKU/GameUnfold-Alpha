"""Read-only GPU selection and per-process environment planning."""
import re
from dataclasses import dataclass

from gameunfold.hardware.probe import GPU

OFFLOAD_KEYS = frozenset({
    "DRI_PRIME", "__NV_PRIME_RENDER_OFFLOAD", "__NV_PRIME_RENDER_OFFLOAD_PROVIDER",
    "__GLX_VENDOR_LIBRARY_NAME", "__VK_LAYER_NV_optimus",
    "MESA_VK_DEVICE_SELECT", "MESA_VK_DEVICE_SELECT_FORCE_DEFAULT_DEVICE",
})


@dataclass(frozen=True)
class Plan:
    gpu: GPU | None
    method: str
    variables: dict[str, str]
    reason: str
    simulated: bool = False

    def launch_environment(self, inherited: dict[str, str]) -> dict[str, str]:
        if self.simulated or self.method == "blocked":
            raise ValueError("Preview is not a valid launch plan")
        if self.method == "system":
            return dict(inherited)
        clean = {key: value for key, value in inherited.items() if key not in OFFLOAD_KEYS}
        return {**clean, **self.variables}


def plan_gpu(gpus: tuple[GPU, ...], choice: str = "auto", *, simulated=False) -> Plan:
    def result(gpu, method, variables, reason):
        return Plan(gpu, method, variables, reason, simulated)

    if choice == "system":
        return result(None, "system", {}, "system")
    usable = [gpu for gpu in gpus if gpu.driver and gpu.driver != "vfio-pci"]
    if choice == "auto":
        if not usable:
            return result(None, "blocked", {}, "no_gpu")
        discrete = [gpu for gpu in usable if gpu.kind == "discrete"]
        if len(discrete) > 1:
            return result(None, "blocked", {}, "multiple_discrete")
        if discrete:
            gpu = discrete[0]
        elif any(item.kind == "discrete" for item in gpus):
            return result(None, "blocked", {}, "no_driver")
        elif len(usable) == 1:
            gpu = usable[0]
        else:
            return result(None, "blocked", {}, "ambiguous")
    else:
        gpu = next((item for item in gpus if item.pci == choice), None)
        if gpu is None:
            return result(None, "blocked", {}, "missing_selection")
        if gpu not in usable:
            return result(gpu, "blocked", {}, "no_driver")

    if not re.fullmatch(r"[0-9a-f]{4}:[0-9a-f]{2}:[0-9a-f]{2}\.[0-7]", gpu.pci):
        return result(gpu, "blocked", {}, "invalid_pci")
    if len(gpus) == 1:
        return result(gpu, "direct", {}, "single")
    if gpu.driver == "nvidia":
        if sum(item.driver == "nvidia" for item in gpus) > 1:
            return result(gpu, "blocked", {}, "multiple_nvidia")
        return result(gpu, "nvidia_prime", {
            "__NV_PRIME_RENDER_OFFLOAD": "1",
            "__GLX_VENDOR_LIBRARY_NAME": "nvidia",
            "__VK_LAYER_NV_optimus": "NVIDIA_only",
        }, "offload")
    if gpu.driver in {"amdgpu", "radeon", "i915", "xe", "nouveau"}:
        pci = gpu.pci.replace(":", "_").replace(".", "_")
        return result(gpu, "mesa_prime", {"DRI_PRIME": f"pci-{pci}"}, "offload")
    return result(gpu, "blocked", {}, "unsupported_driver")
