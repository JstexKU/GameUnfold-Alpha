from gameunfold.runners.gamemode_diagnostics import diagnostic_lines, host_status


def write(root, relative, value):
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(value, encoding="utf-8")


def test_physical_card_one_and_missing_group(tmp_path):
    write(tmp_path, "etc/gamemode.ini", (
        "[general]\ndesiredgov=performance\n[gpu]\n"
        "apply_gpu_optimisations=accept-responsibility\ngpu_device=0\ngpu_vendor=nvidia\n"
    ))
    write(tmp_path, "sys/class/drm/card1/device/vendor", "0x10de")
    write(tmp_path, "sys/devices/system/cpu/cpu0/cpufreq/scaling_governor", "powersave")
    write(tmp_path, "sys/devices/system/cpu/cpu0/cpufreq/scaling_available_governors",
          "performance powersave")
    data = host_status(tmp_path, sandboxed=False, group=lambda: "not_member")
    assert data["cards"] == ("card1",)
    assert data["governor"] == "powersave"
    assert data["desired_available"] is True
    assert data["gpu_device_present"] is False
    english = "\n".join(diagnostic_lines(data, lambda en, ru: en))
    russian = "\n".join(diagnostic_lines(data, lambda en, ru: ru))
    assert "Polkit" in english and "card0" in english and "card1" in english
    assert "gpu_vendor" in english and "не найд" in russian


def test_disabled_gpu_not_error_and_system_override(tmp_path):
    write(tmp_path, "usr/share/gamemode/gamemode.ini",
          "[general]\ndesiredgov=performance\n[gpu]\napply_gpu_optimisations=accept-responsibility")
    write(tmp_path, "etc/gamemode.ini", "[gpu]\napply_gpu_optimisations=0\ngpu_device=1")
    write(tmp_path, "sys/class/drm/card1/device/vendor", "0x10de")
    data = host_status(tmp_path, sandboxed=False, group=lambda: "member")
    assert data["gpu_device_present"] is True
    assert not data["gpu_opt_in"]
    lines = diagnostic_lines(data, lambda en, ru: en)
    assert any("not an error" in line for line in lines)
    assert not any("missing from detected" in line for line in lines)


def test_unknown_and_invalid_governor(tmp_path):
    write(tmp_path, "etc/gamemode.ini", "[general]\ndesiredgov=unavailable")
    data = host_status(tmp_path, sandboxed=False, group=lambda: "unknown")
    assert data["desired_available"] is None and data["gpu_device_present"] is None
    write(tmp_path, "sys/devices/system/cpu/cpu0/cpufreq/scaling_available_governors",
          "performance powersave")
    data = host_status(tmp_path, sandboxed=False, group=lambda: "unknown")
    assert data["desired_available"] is False


def test_malformed_and_oversized_config(tmp_path):
    for value in ("not an ini", "x" * 65537):
        write(tmp_path, "etc/gamemode.ini", value)
        data = host_status(tmp_path, sandboxed=False, group=lambda: "not_defined")
        assert data["config"] == "unknown"
        assert "gpu_opt_in" not in data


def test_flatpak_skips_host_inspection(tmp_path):
    def fail():
        raise AssertionError("must not query sandbox group")
    assert host_status(tmp_path, sandboxed=True, group=fail) == {"scope": "sandbox"}
