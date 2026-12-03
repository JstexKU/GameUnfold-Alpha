# GameUnfold Offline Base — development preview / тестовый комплект

For the project owner's testing only. Not a public release. Redistribution and release signing are pending.

## Проверка / Verification

Распакуйте архив в новый каталог без пробелов в пути. Сверьте SHA256SUMS внешнего архива с доверенным отчётом CI. Внутри каталога комплекта:

    sha256sum -c SHA256SUMS
    bash install.sh . --check

Verify the outer archive checksum against the trusted CI report, then verify the extracted files and run the read-only check above. SHA-256 detects corruption, not publisher authenticity.

Требования: Arch Linux или CachyOS x86_64, совместимый Python ABI, установленные 64- и 32-битные Vulkan-провайдеры, актуальная доверенная база ключей Pacman. Установщик не обновляет и не заменяет системные драйверы. Не запускайте одновременно другие операции Pacman. Сохраните резервную копию важных данных и сохранений игр.

## Установка / Installation

В этой сборке пакет GameUnfold не подписан. Режим установки намеренно откажется работать до появления независимой доверенной подписи пакета. Не отключайте проверку подписей и не импортируйте тестовые ключи CI.

After a separately verified, trusted detached signature for the exact application package is available, place it alongside that package as .sig. Only then:

    sudo bash install.sh . --apply

Review the transaction; cancel if pacman proposes conflicts or removals. No automatic rollback is provided. Start GameUnfold as an ordinary desktop user, not root.

## Состав / Contents

Mandatory signed Arch dependencies, local repository database, UMU Launcher package, application package, installer, checksums and source/snapshot metadata. No GPU drivers, Proton/Wine downloads, game files or separate UMU runtime assets. Installing the application offline does not guarantee that a game can launch offline before its required runtimes have been acquired.

Physical Arch/CachyOS acceptance and public release policy remain pending.
