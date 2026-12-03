# GameUnfold v0.1.0-alpha.1

The first Alpha supports Arch Linux and CachyOS x86_64 with an updated system, loaded Qt 6.12.1 or a patched supported equivalent, and System UMU. It includes a local game library, Steam import, installer analysis, persistent prefixes, save and profile backups, and GameMode and MangoHud integration.

This build improves MSI executable discovery and preserves the prefix and Proton on import. The standalone test launch supports arguments and shows them for confirmation. A user-requested stop has its own status. The exact installed package passed the owner's 11 targeted checks, including MSI import and relaunch, Vulkan/OpenGL, a real VKD3D/DX12 launch, MangoHud, GameMode, and argument forwarding. DXVK rendering in the fresh test prefix was outside this result. The historical MSI exit 225 was not reproduced.

Managed UMU Launcher remains paused. Obtain Proton, Wine and associated runtimes separately from trusted sources. Wine provides no sandbox. Standalone test and library prefixes are separate, so Windows components may need to be installed in each. Some labels can clip in narrow windows. Other distributions, DEB, RPM, AppImage, Flatpak and Offline Base are deferred. See the attached INSTALL.md, VERIFY.md and KNOWN_ISSUES.md.

## Русский

Первая Alpha поддерживает обновлённые Arch Linux и CachyOS x86_64, фактически загруженный Qt 6.12.1 или исправленный поддерживаемый эквивалент и системный UMU. Включены библиотека игр, импорт Steam, анализ установщиков, постоянные префиксы, резервные копии сохранений и профиля, GameMode и MangoHud.

В этой сборке улучшен выбор EXE после MSI и сохраняются префикс и Proton при импорте. Отдельный тестовый запуск показывает аргументы в диалоге подтверждения. Намеренная остановка отображается отдельным статусом. Системный пакет прошёл 11 целевых проверок владельца, включая импорт и повторный запуск из MSI, Vulkan/OpenGL, реальную игру через VKD3D/DX12, MangoHud, GameMode и передачу аргументов. Отрисовка DXVK в новом тестовом префиксе не проверялась. Исторический код MSI 225 не воспроизвёлся.

Управляемый UMU Launcher приостановлен. Proton, Wine и сопутствующие рантаймы получайте отдельно из доверенных источников. Wine не обеспечивает изоляцию. Для отдельного тестового префикса могут потребоваться дополнительные Windows-компоненты. В узком окне некоторые подписи обрезаются. Другие дистрибутивы, DEB, RPM, AppImage, Flatpak и Offline Base отложены. Порядок установки, проверки подписи и ограничения описаны в приложенных INSTALL.md, VERIFY.md и KNOWN_ISSUES.md.
