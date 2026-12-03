# GameUnfold — Arch Linux / CachyOS (development preview)

This unsigned x86_64 package is for the project owner's local testing only.
No public release or AUR publication is authorized. Own-code GPL-3.0-only is selected; third-party review and production signing
remain pending. SHA-256 detects changes, not publisher authenticity.
Obtain the artifact directly from the trusted project Actions run; verify its
source revision against the run's commit before using it.

## Install / Установка

Close GameUnfold and any supervised games. Back up important saves and the
application's XDG data. Extract the complete GitHub Actions artifact into a
new directory, open a terminal there, and inspect build-manifest.json.
Verify all included files:

    sha256sum -c SHA256SUMS

Check that the system is fully updated using your normal distribution procedure,
that multilib is configured (UMU), and that the dependencies in package-info.txt
are available. The tested Alpha support baseline is actually loaded Qt 6.12.1
or a newer supported patched Qt. Verify from the system Python with
`python -c 'from PySide6.QtCore import qVersion; print(qVersion())'`. A distro
build with verified equivalent fixes can be reviewed separately. Use the
distribution's full update procedure and preserve signature checks.
Use pacman to inspect the exact package, replacing VERSION with the version
in build-manifest.json (Alpha preparation uses 0.1.0a1):

    pacman -Qip ./gameunfold-VERSION-1-x86_64.pkg.tar.zst

Only on your explicitly chosen test system, install the local file:

    sudo pacman -U ./gameunfold-VERSION-1-x86_64.pkg.tar.zst

If local signature policy rejects this unsigned development package, stop.
Do not change global signature policy to work around it. If dependencies are
unavailable, stop and report the dependency error. Do not use --nodeps.

Start as your normal desktop user:

    gameunfold

For the experimental handheld session:

    gameunfold --handheld

## Upgrade / Обновление

Verify the new artifact and its source revision, back up XDG data and saves,
then install the exact new package with pacman -U. Do not manually delete
prefixes, library database or saves. The Arch package-release lifecycle still uses a synthetic higher pkgrel.
Separate historical wheel/database migration and DEB/RPM distinct-source
upgrade checks passed in GU-039.03; they do not certify physical Arch upgrades.

A private 0.1.0a1-1 preview and the first Alpha can have the same version and
pkgrel. Use explicit `pacman -U` after verification to replace a preview with
the approved artifact.
Check the full source revision in build-manifest.json and source-revision.txt,
not just the package filename. Do not use the CI-only upgrade fixture.
For the first physical test, use a separate desktop user or an isolated XDG
profile, with a copy of any test saves. Review the current private testing guide
at docs/PRIVATE_PREVIEW_GUIDE.md in the source repository and the PHY-01–16
checklist at docs/PHYSICAL_ACCEPTANCE.md. Do not change global signature policy.

## Uninstall / Удаление

    sudo pacman -R gameunfold

This removes package-owned files, not your games or per-user XDG files.
Keep personal data and backups; do not delete them as part of uninstall.
The usual XDG roots are ~/.config, ~/.local/share, ~/.cache and ~/.local/state,
with GameUnfold-specific subdirectories; configured paths can differ.
Check the Storage and Settings pages before moving any data.

## Validation limits

The CI artifact is produced only after native build, staged import/asset
checks and isolated pacman install/upgrade/remove/reinstall. The upgrade fixture
uses the same source and a higher pkgrel, not a different application version.
Dependencies are represented by installed host versions in the isolated root.
Full clean OS dependency resolution, desktop hooks, real hardware/game
compatibility and signed public release remain separate acceptance gates.
