from gameunfold.hardware.probe import classify, detect_gpus, discover, with_nvidia_vram


def write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)


def pci(root, address, vendor, device, class_id="0x030000"):
    path = root / "bus/pci/devices" / address
    for key, value in {
        "vendor": vendor, "device": device, "class": class_id,
    }.items():
        write(path / key, value)
    return path


def test_hybrid_graphics(tmp_path):
    a = pci(tmp_path, "0000:00:02.0", "0x8086", "0x1234")
    b = pci(tmp_path, "0000:01:00.0", "0x10de", "0x2345", "0x030200")
    pci(tmp_path, "0000:01:00.1", "0x10de", "0x1234", "0x040300")
    write(a / "boot_vga", "1")
    write(b / "boot_vga", "0")
    (b / "driver").symlink_to(tmp_path / "drivers/nvidia")
    gpus = detect_gpus(tmp_path, {
        a.name: "Intel UHD Graphics 770",
        b.name: "NVIDIA GeForce RTX 4060",
    })
    assert len(gpus) == 2
    assert gpus[0].kind == "integrated"
    assert gpus[1].kind == "discrete"
    assert gpus[1].driver == "nvidia"
    assert gpus[1].boot_vga is False
    assert gpus[1].vram_bytes is None


def test_ambiguous_gpu_not_classified(tmp_path):
    path = pci(tmp_path, "0000:05:00.0", "0x1002", "0x1234")
    write(path / "boot_vga", "1")
    write(path / "mem_info_vram_total", "1073741824")
    gpu, = detect_gpus(tmp_path, {})
    assert gpu.kind == "unknown"
    assert gpu.vram_bytes == 1073741824
    assert classify("Intel", "Intel Arc Graphics") == "unknown"
    assert classify("AMD", "AMD Radeon 780M") == "integrated"
    assert classify("AMD", "AMD Radeon RX 7600") == "discrete"


def test_cpu_memory_and_os(tmp_path):
    proc, sys = tmp_path / "proc", tmp_path / "sys"
    write(proc / "cpuinfo", (
        "processor : 0\nmodel name : Example CPU\nphysical id : 0\ncore id : 0\n\n"
        "processor : 1\nmodel name : Example CPU\nphysical id : 0\ncore id : 0\n"
    ))
    write(proc / "meminfo", "MemTotal: 8192 kB\nMemAvailable: 4096 kB\n")
    os_release = tmp_path / "os-release"
    write(os_release, 'PRETTY_NAME="Example Linux"\n')
    data = discover(proc, sys, os_release, {})
    assert data.cpu == "Example CPU"
    assert data.physical_cores == 1
    assert data.logical_cpus == 2
    assert data.memory_total == 8192 * 1024
    assert data.memory_available == 4096 * 1024
    assert data.distro == "Example Linux"
    assert data.gpus == ()


def test_missing_data(tmp_path):
    data = discover(tmp_path, tmp_path, tmp_path / "missing", {})
    assert data.cpu is None
    assert data.logical_cpus is None
    assert data.memory_total is None
    assert data.gpus == ()


def test_nvidia_vram_fallback_matches_pci_and_preserves_kernel(tmp_path, monkeypatch):
    from gameunfold.hardware import probe
    from gameunfold.hardware.diagnostics import CommandResult

    pci(tmp_path, "0000:07:00.0", "0x10de", "0x1234")
    known = pci(tmp_path, "0000:08:00.0", "0x10de", "0x1235")
    write(known / "mem_info_vram_total", "8589934592")
    pci(tmp_path, "0000:09:00.0", "0x1002", "0x1236")
    pci(tmp_path, "0000:0a:00.0", "0x10de", "0x1237")
    data = discover(tmp_path, tmp_path, tmp_path / "missing", {})
    calls = []

    def run(args, timeout):
        calls.append(args)
        assert timeout == 3
        return CommandResult("ok", (
            "00000000:08:00.0, RTX, 580, 12227\n"
            "00000000:07:00.0, RTX, 580, 12227\n"
            "00000000:09:00.0, AMD, 580, 2048\n"
            "00000000:0a:00.0, RTX, 580, 8192\n"
            "00000000:0a:00.0, RTX, 580, 16384\n"
            "00000000:ff:00.0, Other, 580, 9999\n"
        ))

    monkeypatch.setattr(probe, "run", run)
    enriched = with_nvidia_vram(data)
    assert len(calls) == 1
    assert [gpu.vram_bytes for gpu in enriched.gpus] == [12227 * 1024**2, 8589934592, None, None]
    assert [gpu.pci for gpu in enriched.gpus] == [gpu.pci for gpu in data.gpus]
    assert data.gpus[0].vram_bytes is None
    monkeypatch.setattr(probe, "run", lambda *_args, **_kwargs: CommandResult("timeout"))
    assert with_nvidia_vram(data) == data


def test_nvidia_vram_no_query_without_missing_nvidia(tmp_path, monkeypatch):
    from gameunfold.hardware import probe

    known = pci(tmp_path, "0000:08:00.0", "0x10de", "0x1235")
    write(known / "mem_info_vram_total", "8589934592")
    pci(tmp_path, "0000:09:00.0", "0x1002", "0x1236")
    data = discover(tmp_path, tmp_path, tmp_path / "missing", {})
    calls = []
    monkeypatch.setattr(probe, "run", lambda *args, **kwargs: calls.append(args))
    assert with_nvidia_vram(data) is data
    assert not calls


def test_integrated_gpu_memory_pools_are_separate(tmp_path):
    path = pci(tmp_path, "0000:05:00.0", "0x1002", "0x1636")
    (path / "driver").symlink_to(tmp_path / "drivers/amdgpu")
    write(path / "mem_info_vram_total", str(512 * 1024**2))
    write(path / "mem_info_gtt_total", str(8 * 1024**3))
    gpu, = detect_gpus(tmp_path, {path.name: "AMD Renoir"})
    assert gpu.kind == "integrated"
    assert gpu.vram_bytes == 512 * 1024**2
    assert gpu.gtt_bytes == 8 * 1024**3
    write(path / "mem_info_gtt_total", "-1")
    gpu, = detect_gpus(tmp_path, {path.name: "AMD Renoir"})
    assert gpu.gtt_bytes is None
