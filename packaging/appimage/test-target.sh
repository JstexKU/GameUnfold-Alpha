#!/usr/bin/env bash
# Independent target with only system graphics prerequisites installed.
set -euo pipefail
export LC_ALL=C
test "$(id -u)" = 65534
test "$(id -g)" = 65534
test "$(ls /sys/class/net)" = lo
. /etc/os-release
test "$ID" = "$1"
case "$ID" in
    ubuntu) test "$VERSION_ID" = 24.04 ;;
    fedora) test "$VERSION_ID" = 44 ;;
    arch) ;;
    *) exit 1 ;;
esac
printf 'Target: %s\n' "$PRETTY_NAME"
getconf GNU_LIBC_VERSION
# The tested targets must not contain system Python or GameUnfold.
for command in python python3 python3.12 gameunfold; do
    if command -v "$command"; then
        echo "Unexpected system executable: $command" >&2
        exit 1
    else
        echo "$command absent"
    fi
done
temp=$(mktemp -d /tmp/gu-target.XXXXXXXX)
trap 'rm -rf -- "$temp"' EXIT
chmod 755 "$temp"
(cd /payload; sha256sum -c SHA256SUMS)
shopt -s nullglob
images=(/payload/*.AppImage)
test "${#images[@]}" = 1
cp "${images[0]}" "$temp/GameUnfold.AppImage"
chmod 755 "$temp/GameUnfold.AppImage"
mkdir "$temp/home" "$temp/check"
cd "$temp/check"
# Deliberately poison inherited Python paths; AppRun must replace them.
env HOME="$temp/home" QT_QPA_PLATFORM=offscreen GU_PORTABLE_REQUIRE_FONTS=1 GU_PORTABLE_ENV_TEST=1 LD_LIBRARY_PATH=/nonexistent-host-lib PYTHONPATH=/nonexistent-host-python PYTHONHOME=/nonexistent-host-python PYTHONNOUSERSITE= QT_PLUGIN_PATH=/nonexistent-host-qt APPIMAGE_EXTRACT_AND_RUN=1 "$temp/GameUnfold.AppImage" --portable-smoke
echo "PASS: $ID independent target with graphics ABI, bundled runtime, no network or FUSE"
