# GameUnfold v0.1.0-alpha.1 — draft release notes

**UNRELEASED / NOT APPROVED FOR PUBLICATION**

First public Alpha target: Arch Linux / CachyOS x86_64. Python and native package version 0.1.0a1. Proposed GitHub tag v0.1.0-alpha.1. The exact candidate and publication gates are documented in the release evidence.

## What's included / Что нового

- Local game library, Steam import, covers and per-game launch settings.
- Torrent manager, archive/installer analysis and installation workflows.
- Managed Proton and system UMU, graphics diagnostics, GameMode and MangoHud integration.
- Persistent prefixes, save backups, storage management, profile backup/recovery and library health repair.
- English/Russian interface, themes and experimental handheld controls.
- The launcher displays recovery guidance when it cannot open the library database.

## Before installing / Перед установкой

Alpha software: back up saves and application data. Follow the verified release-specific instructions only after publication is approved. Use a fully updated supported system, trusted game files, and a normal user account. Do not disable package signatures or dependency checks. Wine is not a sandbox. Runtime downloads may require network access.

Other distributions, AppImage, Flatpak and Offline Base are deferred for this first public Alpha. Real game compatibility and Steam Deck support are not guaranteed. Known limitations: library health scans can block on slow mounts; profile restore requires closed writers; graphics and runtime compatibility vary. A controlled MSI passed on the Arch runner. Local MSI exit 225 remains under investigation.

## Русский

Первая Alpha рассчитана на Arch Linux и CachyOS x86_64. В ней есть библиотека и импорт Steam, обложки, загрузка торрентов, анализ архивов и установщиков, сохранения и резервное копирование профиля. Управление в портативном режиме экспериментальное.

Для запуска Windows-программ используйте системный UMU и проверенную версию Proton. Управляемый UMU временно приостановлен. Для Alpha требуется полностью обновлённая система с фактически загруженным Qt 6.12.1 или исправленной поддерживаемой версией. Перед обновлением сохраните копию профиля и сохранений. Установку выполняйте после проверки контрольных сумм и подписи владельца. [Установка и удаление](../packaging/arch/INSTALL.md), [известные ограничения](KNOWN_ISSUES.md)

## Evidence and publication gates (internal draft)

The current candidate passed native Arch build and lifecycle CI, exact package and source comparison, local system UMU execution, and a disposable signing rehearsal. Hardware acceptance on RTX 5070, security decisions for native dependencies and external runtimes, final source and notice review, production signing and owner authorization remain open. See [GU-044 audit](ALPHA_CODEX_AUDIT.md).

Once approved, the published channel must include the exact signed manifest and independently verified signing fingerprint.

## Replacement candidate
Managed UMU acquisition and selection are temporarily paused for native Alpha because the reviewed upstream zipapp contains urllib3 2.7.0 with OSV findings. System UMU remains supported; explicitly choose System UMU if an old managed selection is saved. Existing managed files are preserved. GE-Proton and Proton-CachyOS remain available. The previously pinned unsigned e51e400 candidate is historical and must not be published; replacement pins are recorded. No release authorization.

The current candidate is 50cb11e9ccb1953855db9ca6e3b2f7f3b14608b7. Its Arch package SHA256 is `5760992629bdcc3649b404f61a3f8513f04090ce6ba4ea78d54e4cef724f0bcd`. Arch CI validated a synthetic MSI install and relaunch of the installed Windows program. See [final RC and known release gates](ALPHA_FINAL_RC.md).

Historical technical candidate a728030e13285c27e7998afc1b7bf1dc2aaff1c9 was built as Arch CI artifact 15645910432 from run 46953165250. Its package SHA256 is `18dc0c927968355ecc16a0308ff68da109ada251d334e45830e669c1fecfe079`. [Candidate pin](release-evidence/alpha-codex-candidate.json)

Historical revision 0eaaef2165a1d43f8c77eb85c7ed01eab147e2d6 and its exact review 46840667694 are retained for evidence lineage. Publication status stays blocked.
