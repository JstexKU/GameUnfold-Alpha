"""Advisory host checks for GameMode, without changing system settings."""
import configparser
import grp
import os
import re
from pathlib import Path

from gameunfold.hardware.sandbox import is_flatpak


def _read(path, limit=4096):
    try:
        with path.open("rb") as handle:
            data = handle.read(limit + 1)
        return data.decode("utf-8").strip() if len(data) <= limit else None
    except (OSError, UnicodeError):
        return None


def group_status():
    try:
        gid = grp.getgrnam("gamemode").gr_gid
        return "member" if gid in {*os.getgroups(), os.getegid()} else "not_member"
    except KeyError:
        return "not_defined"
    except OSError:
        return "unknown"


def host_status(root=Path("/"), *, sandboxed=None, group=None):
    """Inspect system files, not the daemon's merged/effective configuration."""
    if sandboxed is None:
        sandboxed = is_flatpak()
    if sandboxed:
        return {"scope": "sandbox"}
    result = {"scope": "host", "group": (group or group_status)()}
    cpu = root / "sys/devices/system/cpu/cpu0/cpufreq"
    current = _read(cpu / "scaling_governor")
    available = _read(cpu / "scaling_available_governors")
    token = r"[A-Za-z0-9_-]{1,40}"
    result["governor"] = current if current and re.fullmatch(token, current) else None
    governors = available.split() if available else []
    result["available"] = (
        tuple(governors) if governors and all(re.fullmatch(token, g) for g in governors)
        else ()
    )
    cards = []
    for path in (root / "sys/class/drm").glob("card*"):
        if re.fullmatch(r"card[0-9]{1,6}", path.name):
            vendor = _read(path / "device/vendor")
            if vendor and re.fullmatch(r"0x[0-9a-fA-F]{4}", vendor):
                cards.append(path.name)
    result["cards"] = tuple(sorted(cards))
    parser = configparser.ConfigParser(interpolation=None, strict=False)
    found = False
    for relative in ("usr/share/gamemode/gamemode.ini", "etc/gamemode.ini"):
        path = root / relative
        try:
            if not path.exists():
                continue
            value = _read(path, 65536) if path.is_file() else None
            if value is None:
                result["config"] = "unknown"
                return result
            parser.read_string(value)
            found = True
        except (OSError, configparser.Error):
            result["config"] = "unknown"
            return result
    result["config"] = "system_files" if found else "defaults"
    desired = parser.get("general", "desiredgov", fallback="performance").strip()
    result["desired"] = desired if re.fullmatch(token, desired) else None
    result["desired_available"] = (
        desired in result["available"] if result["desired"] and result["available"] else None
    )
    enabled = parser.get("gpu", "apply_gpu_optimisations", fallback="0").strip()
    result["gpu_opt_in"] = enabled == "accept-responsibility"
    device = parser.get("gpu", "gpu_device", fallback="0").strip()
    result["gpu_device"] = (
        "card" + str(int(device)) if re.fullmatch(r"[0-9]{1,6}", device) else None
    )
    result["gpu_device_present"] = (
        result["gpu_device"] in cards if cards and result["gpu_device"] else None
    )
    result["gpu_vendor_option"] = parser.has_option("gpu", "gpu_vendor")
    return result


def diagnostic_lines(data, tr):
    if data.get("scope") == "sandbox":
        return [tr("Host GameMode configuration not checked inside Flatpak.",
                   "Настройки GameMode хоста из Flatpak не проверяются.")]
    if data.get("scope") != "host":
        return []
    lines = []
    group = data.get("group")
    if group == "not_member":
        lines.append(tr(
            "Session lacks gamemode group; distro Polkit policy may restrict optimizations.",
            "В сессии нет группы gamemode; правила Polkit могут ограничивать оптимизации.",
        ))
    elif group == "member":
        lines.append(tr("Session belongs to gamemode group (not proof of authorization).",
                        "Сессия в группе gamemode (не гарантия авторизации)."))
    elif group == "not_defined":
        lines.append(tr("gamemode group not defined; distro policy may differ.",
                        "Группа gamemode отсутствует; правила дистрибутива могут отличаться."))
    if data.get("governor"):
        lines.append(tr("CPU0 governor: ", "Режим CPU0: ") + data["governor"])
    if data.get("config") == "unknown":
        lines.append(tr("System GameMode configuration unreadable or invalid.",
                        "Системная конфигурация GameMode недоступна или некорректна."))
    else:
        if data.get("desired_available") is False:
            lines.append(tr(
                "Requested system governor not in CPU0 available list: ",
                "Запрошенный системный режим отсутствует в списке CPU0: ",
            ) + data["desired"])
        if data.get("gpu_opt_in") is False:
            lines.append(tr("Optional GPU optimizations not opted in (not an error).",
                            "Необязательные оптимизации GPU не включены (не ошибка)."))
        elif data.get("gpu_opt_in"):
            if data.get("gpu_device_present") is False:
                lines.append(tr("Configured DRM device missing from detected cards: ",
                                "Настроенное DRM-устройство не найдено: ") + data["gpu_device"])
            elif data.get("gpu_device_present") is None:
                lines.append(tr("Configured GPU device could not be verified.",
                                "Не удалось проверить настроенное GPU-устройство."))
        if data.get("gpu_vendor_option"):
            lines.append(tr("Review gpu_vendor: not a standard GameMode 1.8.2 setting.",
                            "Проверьте gpu_vendor: нештатный параметр GameMode 1.8.2."))
    if data.get("cards"):
        lines.append(tr("Detected DRM cards: ", "Обнаруженные DRM-карты: ") + ", ".join(data["cards"]))
    lines.append(tr(
        "System files and CPU0 sample only; user/daemon overrides and Polkit not tested.",
        "Только системные файлы и CPU0; переопределения и права Polkit не проверены.",
    ))
    return lines
