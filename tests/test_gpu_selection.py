from dataclasses import replace

import pytest

from gameunfold.graphics.selection import plan_gpu
from gameunfold.graphics.simulation import AMD, NVIDIA, RADEON, SCENARIOS


@pytest.mark.parametrize("case,method", [
    ("intel_nvidia", "nvidia_prime"),
    ("amd_nvidia", "nvidia_prime"),
    ("amd_amd", "mesa_prime"),
    ("intel_arc", "mesa_prime"),
    ("igpu", "direct"),
    ("dual_discrete", "blocked"),
    ("dual_nvidia", "blocked"),
    ("unknown", "blocked"),
])
def test_scenarios(case, method):
    plan = plan_gpu(SCENARIOS[case], simulated=True)
    assert plan.method == method
    with pytest.raises(ValueError):
        plan.launch_environment({})


def test_single_gpu_no_offload():
    plan = plan_gpu((NVIDIA,))
    assert plan.gpu == NVIDIA
    assert plan.variables == {}
    assert plan.launch_environment({"DRI_PRIME": "1", "PATH": "/bin"}) == {"PATH": "/bin"}


def test_manual_mesa():
    plan = plan_gpu((AMD, RADEON), RADEON.pci)
    assert plan.variables == {"DRI_PRIME": "pci-0000_03_00_0"}
    assert plan.launch_environment({"__NV_PRIME_RENDER_OFFLOAD": "1", "PATH": "/bin"}) == {
        "PATH": "/bin", "DRI_PRIME": "pci-0000_03_00_0",
    }


def test_nvidia_offload():
    plan = plan_gpu((AMD, NVIDIA))
    assert plan.gpu == NVIDIA
    assert plan.variables["__NV_PRIME_RENDER_OFFLOAD"] == "1"
    assert "DRI_PRIME" not in plan.launch_environment({"DRI_PRIME": "1"})


def test_explicit_selection_multiple_nvidia():
    devices = SCENARIOS["dual_nvidia"]
    assert plan_gpu(devices, devices[0].pci).reason == "multiple_nvidia"


def test_missing_selection_and_system():
    assert plan_gpu((NVIDIA,), "0000:99:00.0").method == "blocked"
    env = {"DRI_PRIME": "1"}
    assert plan_gpu((), "system").launch_environment(env) == env
    assert plan_gpu(()).method == "blocked"


def test_discrete_without_driver_does_not_silently_fallback():
    assert plan_gpu((AMD, replace(NVIDIA, driver=None))).reason == "no_driver"
