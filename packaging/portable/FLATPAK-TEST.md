# GameUnfold Flatpak — private development test / закрытая тестовая сборка

Unsigned x86_64 development bundle, not a Flathub release or offline-full bundle. Only install from the trusted private CI artifact after reviewing its source revision, OSTree commit and SHA256SUMS. A checksum is not an independent publisher signature.

    sha256sum -c SHA256SUMS
    cat source-revision.txt ostree-commit.txt
    flatpak --user remote-add --if-not-exists flathub https://flathub.org/repo/flathub.flatpakrepo
    flatpak --user install flathub org.freedesktop.Platform//25.08 org.freedesktop.Platform.Compat.i386//25.08
    flatpak --user install flathub org.freedesktop.Platform.VulkanLayer.MangoHud//25.08
    flatpak --user install --bundle GameUnfold-development-*-x86_64.flatpak
    flatpak --user info --show-commit io.github.JstexKU.GameUnfold
    flatpak run io.github.JstexKU.GameUnfold

Compare the installed commit with ostree-commit.txt. Flatpak selects driver extensions matching the host, do not install mismatched NVIDIA drivers. The initial runtime/Proton downloads need Internet. The SDK is only required for building, not running. MangoHud is optional.

For external game folders grant only the selected absolute path:

    flatpak override --user --filesystem=/absolute/path/to/games:rw io.github.JstexKU.GameUnfold

Revoke with --nofilesystem=/absolute/path/to/games. Never grant all host/home just to make games work. Existing installation with the same ID and its data may be reused; back up app data before installing. Do not uninstall with --delete-data unless explicitly deleting the profile.

Русский: это не публичный релиз. Встроенный UMU использует приватное хранилище. Steam на хосте недоступен; GameMode не подтверждён, физические контроллеры, реальная производительность игр и аппаратная графика требуют ручной проверки. MangoHud Vulkan-слой и звуковой поток проверены автоматически. Внешним каталогам выдавайте только точечные разрешения. При первом запуске нужен интернет для загрузки игровых компонентов.
