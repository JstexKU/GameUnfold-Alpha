#!/usr/bin/env bash
# Development package; redistribution is not authorized yet.
set -euo pipefail
export LC_ALL=C.UTF-8
test "$(id -u)" -ne 0
source_archive=$(realpath "${2:?Specify committed source archive}")
revision=${3:?Specify original Git revision}
[[ "$revision" =~ ^[0-9a-f]{40}$ ]]
output=$(realpath -m "${1:?Specify output directory}")
mkdir -p "$output"
work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
mkdir "$work/source"
tar -xf "$source_archive" -C "$work/source"
cd "$work/source"
version=$(python3 -c 'import tomllib; print(tomllib.load(open("pyproject.toml","rb"))["project"]["version"])')
if [[ "$version" =~ ^([0-9]+(\.[0-9]+)+)a([1-9][0-9]*)$ ]]; then
  base_version=${BASH_REMATCH[1]}
  version="$base_version~alpha${BASH_REMATCH[3]}"
  dpkg --compare-versions "$version-1" lt "$base_version-1"
elif [[ ! "$version" =~ ^[0-9]+(\.[0-9]+)+$ ]]; then
  echo "Unsupported project version: $version" >&2
  exit 1
fi
test "$(dpkg --print-architecture)" = amd64
root="$work/package"
mkdir -p "$root/DEBIAN" "$root/opt/gameunfold" "$root/usr/bin"
# A private dependency directory avoids relocating a virtualenv or modifying system Python.
python3 packaging/qt-audit/prepare-native-project.py prepare .
python3 -m venv "$work/build-env"
mkdir "$work/qt-wheels"
"$work/build-env/bin/python" -m pip download --disable-pip-version-check --no-deps --only-binary=:all: --dest "$work/qt-wheels" 'PySide6-Essentials==6.12.0' 'shiboken6==6.12.0'
python3 packaging/deb/prune-qt.py verify-wheels "$work/qt-wheels"
"$work/build-env/bin/python" -m pip install --disable-pip-version-check --no-index --no-deps --target "$root/opt/gameunfold/python" "$work/qt-wheels/"*.whl
"$work/build-env/bin/python" -m pip install --disable-pip-version-check --no-deps --target "$root/opt/gameunfold/python" .
python3 packaging/qt-audit/prepare-native-project.py verify "$root/opt/gameunfold/python"
python3 packaging/deb/prune-qt.py prune "$root/opt/gameunfold/python" "$work/qt-wheels" "$output/qt-pruning.json"
find "$root/opt/gameunfold/python" -type d -name __pycache__ -prune -exec rm -rf {} +
rm -rf "$root/opt/gameunfold/python/bin"
cat > "$root/usr/bin/gameunfold" <<'EOF'
#!/bin/sh
exec /usr/bin/python3 -I -c 'import sys; sys.path.insert(0, "/opt/gameunfold/python"); from gameunfold.ui.app import main; sys.exit(main())' "$@"
EOF
chmod 755 "$root/usr/bin/gameunfold"
install -Dm644 packaging/linux/gameunfold.desktop "$root/usr/share/applications/gameunfold.desktop"
install -Dm644 src/gameunfold/assets/gameunfold.svg "$root/usr/share/icons/hicolor/scalable/apps/gameunfold.svg"
install -Dm644 LICENSE "$root/usr/share/doc/gameunfold/LICENSE"
cmp LICENSE "$root/usr/share/doc/gameunfold/LICENSE"
printf '%s\n' "$revision" > "$root/usr/share/doc/gameunfold/source-revision"
install -m644 packaging/appimage/qt-pruning-manifest.json "$root/opt/gameunfold/qt-pruning-manifest.json"
cat > "$root/DEBIAN/control" <<EOF
Package: gameunfold
Version: $version-1
Architecture: amd64
Maintainer: GameUnfold development team
Section: games
Priority: optional
Depends: python3 (>= 3.12), python3 (<< 3.13), libgl1, libegl1, libxkbcommon0, libxkbcommon-x11-0, libxcb-cursor0, libxcb-icccm4, libxcb-image0, libxcb-keysyms1, libxcb-render-util0, libxcb-xinerama0, libxcb1, libxcb-util1, libxcb-xkb1, libxcb-randr0, libxcb-shape0, libxcb-shm0, libxcb-sync1, libxcb-render0, libxcb-xfixes0, libx11-6, libx11-xcb1, libxext6, libxi6, libxrender1, libice6, libsm6, libdbus-1-3, libfontconfig1, libglib2.0-0t64, libgssapi-krb5-2
Suggests: gamemode, mangohud, bubblewrap, innoextract, python3-libtorrent
Description: Linux gaming launcher (development build)
 Private Python dependencies for Ubuntu 24.04 amd64.
EOF
dpkg-deb --root-owner-group --build "$root" "$output/gameunfold_${version}-1_amd64.deb"
dpkg-deb --info "$output/gameunfold_${version}-1_amd64.deb"
dpkg-deb --fsys-tarfile "$output/gameunfold_${version}-1_amd64.deb" | tar -tf - > "$output/deb-payload-paths.txt"
grep -Fx "./opt/gameunfold/qt-pruning-manifest.json" "$output/deb-payload-paths.txt"
grep -Fx "./usr/share/doc/gameunfold/LICENSE" "$output/deb-payload-paths.txt"
stat -c 'DEB package bytes: %s' "$output/gameunfold_${version}-1_amd64.deb"
