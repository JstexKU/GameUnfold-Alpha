from gameunfold.hardware.diagnostics import (
    libraries_32,
    normalize_pci,
    parse_nvidia,
    parse_vulkan,
    run,
)


def test_nvidia():
    devices = parse_nvidia("00000000:07:00.0, NVIDIA GeForce RTX 5070, 580.10, 12227\n")
    assert len(devices) == 1
    assert devices[0].pci == "0000:07:00.0"
    assert devices[0].memory_mib == 12227
    assert parse_nvidia("0000:01:00.0, Example, 1.0, [N/A]")[0].memory_mib is None
    assert normalize_pci("00000001:03:00.0") == "0001:03:00.0"


def test_vulkan():
    version, devices = parse_vulkan(
        "Vulkan Instance Version: 1.4.300\n"
        "GPU0:\n apiVersion = 1.3.280\n deviceName = Example GPU\n"
        " deviceType = PHYSICAL_DEVICE_TYPE_DISCRETE_GPU\n driverName = NVIDIA\n"
        "GPU1:\n deviceName = llvmpipe\n deviceType = PHYSICAL_DEVICE_TYPE_CPU\n"
    )
    assert version == "1.4.300"
    assert devices[0].api == "1.3.280"
    assert devices[1].kind == "PHYSICAL_DEVICE_TYPE_CPU"
    assert parse_vulkan("") == (None, ())


def test_32bit_headers(tmp_path):
    (tmp_path / "libvulkan.so.1").write_bytes(b"\x7fELF\x01")
    (tmp_path / "libGL.so.1").write_bytes(b"\x7fELF\x02")
    assert libraries_32((tmp_path,)) == ("libvulkan.so.1",)


def test_missing_tool(monkeypatch):
    monkeypatch.setenv("PATH", "")
    assert run(["vulkaninfo", "--summary"]).status == "missing"


def test_feature_readiness_uses_read_only_probes(monkeypatch):
    from gameunfold.hardware import readiness

    def missing():
        raise ModuleNotFoundError("missing binding", name="libtorrent")

    def broken():
        raise OSError("incompatible library")

    monkeypatch.setattr(readiness.shutil, "which", lambda name: "/usr/bin/" + name if name == "umu-run" else None)
    monkeypatch.setattr(readiness, "torrent_version", missing)
    monkeypatch.setattr(readiness, "archive_version", lambda: "libarchive.so.13")
    monkeypatch.setattr(readiness, "controller_library", broken)
    checks = {item.key: item for item in readiness.discover_readiness()}
    assert checks["umu"].status == "found"
    assert checks["torrent"].status == "missing"
    assert checks["archive"].status == "found"
    assert checks["controller"].status == "error"
    assert checks["gamemode"].status == checks["mangohud"].status == checks["isolation"].status == "missing"
    monkeypatch.setattr(readiness, "torrent_version", lambda: "2.0.11")
    assert readiness.discover_readiness()[1].detail == "2.0.11"


def test_feature_readiness_report_localized():
    from gameunfold.hardware.readiness import FeatureCheck
    from gameunfold.ui.diagnostics import format_readiness

    checks = (
        FeatureCheck("umu", "found", "/usr/bin/umu-run"),
        FeatureCheck("torrent", "error", "ABI mismatch"),
        FeatureCheck("controller", "missing"),
    )
    ru = format_readiness(checks, True)
    en = format_readiness(checks, False, details=True)
    assert "Windows-игры" in ru
    assert "необязательно" in ru
    assert "libtorrent-rasterbar" in ru
    assert "ABI mismatch" not in ru
    assert "ABI mismatch" in en and "not game compatibility" in en
    assert "sdl2-compat" in en
    assert format_readiness((), True) == "Компоненты не проверены"
