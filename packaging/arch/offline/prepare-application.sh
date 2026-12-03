#!/usr/bin/env bash
set -euo pipefail
export LC_ALL=C.UTF-8
export QT_QPA_PLATFORM=offscreen
test "$(id -u)" != 0
work=${1:?job work directory required}
test -d "$work"
root=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../../.." && pwd)
cd "$root"
mkdir "$work/application" "$work/build-home"
version=$(/usr/bin/python -c 'import tomllib; print(tomllib.load(open("pyproject.toml","rb"))["project"]["version"])')
/usr/bin/python scripts/prepare_arch_package.py "$work/app-source"
cp /etc/makepkg.conf "$work/app-makepkg.conf"
printf '\nPKGEXT=%s\n' "'.pkg.tar.zst'" >> "$work/app-makepkg.conf"
export HOME="$work/build-home"
export XDG_CONFIG_HOME="$HOME/.config" XDG_CACHE_HOME="$HOME/.cache"
export XDG_DATA_HOME="$HOME/.local/share" XDG_STATE_HOME="$HOME/.local/state"
export PKGDEST="$work/application" SRCDEST="$work/app-source"
export BUILDDIR="$work/app-build" PIP_NO_INDEX=1
mkdir "$BUILDDIR"
cd "$work/app-source"
makepkg --config "$work/app-makepkg.conf" --noconfirm --nosign --cleanbuild
package="$PKGDEST/gameunfold-$version-1-x86_64.pkg.tar.zst"
test -f "$package" && test ! -L "$package"
/usr/bin/python "$root/scripts/validate_arch_package.py" "$package" "$version"
cp source-revision.txt "$PKGDEST/"
test "$(cat "$PKGDEST/source-revision.txt")" = "$(git -C "$root" rev-parse HEAD)"
# Bind the application to the snapshot Python major/minor, not just python>=3.12.
python_version=$(awk -F'|' '$2=="python" {print $3}' "$work/bundle-dependencies.txt")
[[ "$python_version" =~ ^([0-9]+:)?([0-9]+\.[0-9]+)\. ]]
snapshot_abi="${BASH_REMATCH[2]}"
host_abi=$(/usr/bin/python -c 'import sys; print("%d.%d" % sys.version_info[:2])')
test "$snapshot_abi" = "$host_abi" || { echo "Snapshot Python $snapshot_abi differs from build Python $host_abi" >&2; exit 1; }
printf '%s\n' "$host_abi" > "$PKGDEST/python-abi.txt"
(cd "$PKGDEST"; sha256sum "gameunfold-$version-1-x86_64.pkg.tar.zst" source-revision.txt python-abi.txt > SHA256SUMS)
printf 'Application: gameunfold %s-1\nPython ABI: %s\nSource revision: %s\nUnsigned development package; not installed.\n' "$version" "$host_abi" "$(cat "$PKGDEST/source-revision.txt")" > "$work/application-report.txt"
cp "$PKGDEST/SHA256SUMS" "$work/application-payload.sha256"
cat "$work/application-report.txt"
