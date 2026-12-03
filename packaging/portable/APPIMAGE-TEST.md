# GameUnfold AppImage — private development test / закрытая тестовая сборка

Unsigned x86_64 CI artifact; not a public release. Verify SHA256SUMS and source-revision.txt against the trusted Actions run. Hashes detect transfer corruption, not independent publisher authenticity.

    sha256sum -c SHA256SUMS
    cat source-revision.txt
    chmod +x GameUnfold-development-*-x86_64.AppImage
    ./GameUnfold-development-*-x86_64.AppImage

Run in an isolated test profile to preserve existing settings:

    mkdir -p "$HOME/gameunfold-portable-test"/{config,data,cache,state}
    env XDG_CONFIG_HOME="$HOME/gameunfold-portable-test/config" XDG_DATA_HOME="$HOME/gameunfold-portable-test/data" XDG_CACHE_HOME="$HOME/gameunfold-portable-test/cache" XDG_STATE_HOME="$HOME/gameunfold-portable-test/state" ./GameUnfold-development-*-x86_64.AppImage

If FUSE is unavailable, use APPIMAGE_EXTRACT_AND_RUN=1 with the same command.
Host graphics drivers, UMU, Proton, and optional gaming tools are not replaced by this AppImage. Check diagnostics before launching games. Real hardware, actual game performance, native FUSE, and desktop font warnings remain physical acceptance items.

Русский: сборка без подписи, только для проверки владельцем проекта. Сверьте ревизию и контрольную сумму, запускайте в отдельном профиле. При отсутствии FUSE используйте APPIMAGE_EXTRACT_AND_RUN=1. Системные игровые компоненты и драйверы не заменяются. Не удаляйте существующие настройки и префиксы.

Managed UMU uses a host `python3` (not the bundled Python) to execute its verified upstream zipapp. The private development AppImage includes fixed `--portable-umu-gui` and `--portable-umu-runtime` CI acceptance entrypoints. Native extract-and-run real runtime acceptance is separate from offline independent target smoke; physical FUSE and target-distro Windows runtime are not implied by it.

The bundled Python uses the host's maintained CA certificates for HTTPS; install/update the distribution's `ca-certificates` package when missing. Explicit `SSL_CERT_FILE`/`SSL_CERT_DIR` settings are preserved. TLS and hostname verification remain enabled.
