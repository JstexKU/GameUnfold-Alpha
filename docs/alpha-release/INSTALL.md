# Install GameUnfold v0.1.0-alpha.1

Supported on a fully updated Arch Linux or CachyOS x86_64 desktop with the system UMU Launcher package and Qt 6.12.1 or a supported version with equivalent fixes. Follow your distribution's normal full update procedure. Check the loaded Qt with:

```sh
python -c 'from PySide6.QtCore import qVersion; print(qVersion())'
```

Download the Arch package and its detached signature from the same GitHub prerelease. Verify the SHA256 and signatures using VERIFY.md and the independently confirmed OpenPGP fingerprint.

If your pacman keyring has no trusted copy of the publisher's key, and you approve trusting that verified key for packages:

```sh
sudo pacman-key --add gameunfold-public.asc
sudo pacman-key --finger B765965AAF240C63F64D66DA8335B81DB9832856
sudo pacman-key --lsign-key B765965AAF240C63F64D66DA8335B81DB9832856
```

Keep the package and matching .sig together. To install, or to explicitly replace a private preview with the same version and pkgrel:

```sh
sudo pacman -U ./gameunfold-0.1.0a1-1-x86_64.pkg.tar.zst
gameunfold
```

Keep pacman's signature and dependency checks enabled. Close the app and supervised games, back up your profile and saves, and verify any newer package before upgrading with pacman -U. To uninstall, run `sudo pacman -R gameunfold`. This removes package-owned files. The library, games, prefixes and saves remain in your personal directories.

Managed UMU Launcher is paused. Use System UMU and a trusted Proton build. Proton and Steam Runtime downloads are separate from the Arch package. Wine runs with your user permissions. A separate test prefix may need Windows components that are already installed in a library prefix.
