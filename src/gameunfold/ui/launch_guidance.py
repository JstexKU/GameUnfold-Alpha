"""Localized guidance for diagnostic signatures; no automatic repair execution."""
from gameunfold.runners.diagnose import Diagnosis

GUIDANCE = {
    "missing_dll": (
        ("DLL or its dependency could not be loaded. Verify game files and official prerequisites; "
         "do not download individual DLLs from unknown sites."),
        ("Не загружается DLL или её зависимость. Проверь файлы игры и официальные компоненты; "
         "не скачивай отдельные DLL с неизвестных сайтов."),
    ),
    "dll_import": (
        "DLL import failed. Inspect the detailed Proton log to identify the missing dependency.",
        "Ошибка импорта DLL. Проверь подробный журнал Proton для определения зависимости.",
    ),
    "vc2022": (
        ("Possible Visual C++ 2015–2022 dependency. For a library game, consider the vcrun2022 "
         "operation in Prefixes after making a backup."),
        ("Возможна нехватка Visual C++ 2015–2022. Для игры из библиотеки можно попробовать "
         "vcrun2022 в разделе «Префиксы» после резервного копирования."),
    ),
    "d3dx9": (
        "Possible legacy DirectX dependency. Consider d3dx9 in Prefixes after backup.",
        "Возможна нехватка старых компонентов DirectX. Проверь d3dx9 в «Префиксах» после копии.",
    ),
    "dotnet": (
        ("Check the game's required .NET version. Wine Mono and native .NET are not interchangeable "
         "for every game. Do not install a random version."),
        ("Уточни требуемую версию .NET. Wine Mono и нативный .NET не всегда взаимозаменяемы. "
         "Не устанавливай произвольную версию."),
    ),
    "vulkan": (
        "Check Vulkan diagnostics, the selected GPU and the 32/64-bit driver libraries.",
        "Проверь Vulkan в «Диагностике», выбранный GPU и 32/64-битные библиотеки драйвера.",
    ),
    "dxvk": (
        "Check Vulkan and try a known compatible Proton version with a prefix backup.",
        "Проверь Vulkan и попробуй совместимую версию Proton с резервной копией префикса.",
    ),
    "vkd3d": (
        ("Check Direct3D 12/Vulkan support and game requirements; "
         "compare a supported Proton version."),
        "Проверь поддержку Direct3D 12/Vulkan и требования игры; сравни совместимые версии Proton.",
    ),
    "prefix": (
        "Check storage availability and ownership; restore a known good backup if appropriate.",
        "Проверь доступность накопителя и владельца префикса; при необходимости восстанови копию.",
    ),
    "disk": (
        "Check free space on the game, prefix and runtime volumes before retrying.",
        "Проверь свободное место на накопителях игры, префикса и runtime.",
    ),
    "permission": (
        "Check file permissions and mount options. Do not run the launcher as root.",
        "Проверь права доступа и параметры монтирования. Не запускай лаунчер от root.",
    ),
    "runtime": (
        "Check UMU installation, network and runtime availability. See the official UMU guide.",
        "Проверь установку UMU, сеть и доступность runtime. См. официальную документацию UMU.",
    ),
    "runner": (
        "Refresh the Proton manager and select a valid installed runner.",
        "Обнови список в менеджере Proton и выбери установленную рабочую версию.",
    ),
    "gpu": (
        "Refresh hardware detection and review the real GPU preference.",
        "Обнови определение оборудования и проверь выбор реального GPU.",
    ),
    "executable": (
        "Check the selected executable and the game installation.",
        "Проверь выбранный EXE и целостность установки игры.",
    ),
    "missing_file": (
        "Check the executable, runner and storage paths before retrying.",
        "Проверь пути к EXE, Proton и накопителям перед повторным запуском.",
    ),
    "crash": (
        "A crash signature was found. Check the detailed log and compare a compatible runner.",
        "Обнаружен признак сбоя. Проверь подробный журнал и совместимую версию Proton.",
    ),
    "memory": (
        "Check available RAM/swap and game requirements; close unneeded applications.",
        "Проверь доступную ОЗУ, swap и требования игры; закрой ненужные приложения.",
    ),
    "lock": (
        "Another operation may hold the manager lock. Close games or wait for it to finish.",
        "Возможно, другая операция удерживает блокировку. Закрой игру или дождись её завершения.",
    ),
}

OUTCOMES = {
    "cancelled": ("Stop requested by user", "Запрошена остановка пользователем"),
    "failure": ("Launch failed or returned nonzero", "Ошибка запуска или ненулевой код"),
    "exit_zero": ("Process returned zero; gameplay not verified", "Код 0; сама игра не проверена"),
    "unknown": ("Exit status unknown", "Код завершения неизвестен"),
}


def render(result: Diagnosis, ru: bool) -> str:
    language = int(ru)
    lines = [OUTCOMES[result.outcome][language]]
    if result.exit_code is not None:
        lines.append(("Exit code: ", "Код завершения: ")[language] + str(result.exit_code))
    if result.truncated:
        lines.append((
            "Log or findings were limited.", "Журнал или список признаков ограничен.",
        )[language])
    lines.append((
        "Signatures are clues, not proven root causes. Nothing is changed automatically.",
        "Признаки — подсказки, а не доказанная причина. Автоматических изменений нет.",
    )[language])
    if not result.findings:
        lines.append((
            "No known signatures. If launch failed, inspect a detailed Proton log.",
            "Известные признаки не найдены. При сбое проверь подробный журнал Proton.",
        )[language])
    for finding in result.findings:
        lines.append("")
        lines.append(f"{finding.code}: {finding.detail}" if finding.detail else finding.code)
        lines.append(GUIDANCE.get(finding.code, ("Review log.", "Проверь журнал."))[language])
    return "\n".join(lines)
