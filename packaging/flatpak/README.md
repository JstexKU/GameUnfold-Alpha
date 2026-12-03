# GameUnfold Flatpak — development sandbox

Experimental build, not a release. The default manifest grants network,
Wayland/fallback X11 and DRI, but not host/home filesystem access or unrestricted
host command execution. Host UMU, Steam dispatch, GameMode/MangoHud and nested
Bubblewrap/Proton are not validated in this packaging. Use native packages or
AppImage for host-tool integration; actual game tests are still pending.

For a selected existing external game directory only (replace the example
with your real absolute path), an explicit user grant may be used:

    flatpak override --user --filesystem=/absolute/path/to/games:rw io.github.JstexKU.GameUnfold

Revoke this grant:

    flatpak override --user --nofilesystem=/absolute/path/to/games io.github.JstexKU.GameUnfold

The grant allows the app to read and write that directory; do not grant home or
host indiscriminately. File chooser portals and real controllers still need
desktop validation. SDL2 availability is not a controller connection test.
No host-escape permission is requested.

## Русский

Экспериментальная сборка, не релиз. По умолчанию разрешены сеть, графический
интерфейс и DRI; полный доступ к домашнему каталогу и выполнение команд на
хосте не предоставляются. Для системных UMU и Steam используйте нативную
версию или AppImage; реальные запуски игр пока не подтверждены.
Для внешнего каталога игр можно отдельно разрешить чтение и запись командой
выше, заменив пример своим абсолютным путём. Второй командой доступ можно
отозвать. Порталы выбора файлов, реальные контроллеры, MangoHud, GameMode
и вложенная изоляция требуют отдельных проверок.

References: https://docs.flatpak.org/en/latest/sandbox-permissions.html
and https://docs.flatpak.org/en/latest/flatpak-command-reference.html

## Experimental UMU/multiarch probe

The verified upstream UMU 1.4.4 zipapp is staged under `/app/libexec/gameunfold`,
not exposed on PATH. The manifest enables multiarch and declares the matching
Freedesktop 25.08 i386 runtime and GL32 extension points. CI explicitly installs
the signed i386 compatibility runtime, checks the UMU version without network,
executes the actual 32-bit glibc via its loader and reports visible 32-bit graphics
ELF libraries. This does not establish hardware rendering, GL32 driver availability,
pressure-vessel or Windows game compatibility. No new host filesystem, broad
device, audio or D-Bus permissions are added. Do not expose UMU to the normal
launcher until real Proton execution and the required sandbox permissions have
been reviewed and verified.

Upstream references:
- https://github.com/Open-Wine-Components/umu-launcher/releases/tag/1.4.4
- https://github.com/Open-Wine-Components/umu-launcher/blob/main/packaging/flatpak/org.openwinecomponents.umu.umu-launcher.yml
- https://docs.flatpak.org/en/latest/multiarch.html

## Bundled runner integration (.07.4, pending CI)
The installed `/app/bin/umu-run` wrapper uses the pinned upstream zipapp and
forces `container=flatpak` plus private runtime storage under
`~/.var/app/io.github.JstexKU.GameUnfold/data/gameunfold/runtime`. No access to
host Steam runtime is granted. The narrow Background portal talk permission
is now declared for the nested runtime (previously test-only). Existing
managed Proton and Wine prefix paths remain unchanged. This replaces the
previous probe-only PATH limitation; full production acceptance is pending.
