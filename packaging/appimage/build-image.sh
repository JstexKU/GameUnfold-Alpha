#!/usr/bin/env bash
# Package and test with networking disabled, inside the prepared container.
set -euo pipefail
export LC_ALL=C.UTF-8
test "$(id -u)" = 0
test "$(ls /sys/class/net)" = lo
test -d /work/GameUnfold.AppDir
# Required commands from the pinned appimagetool source. Check all at once.
missing=()
for tool in file mksquashfs desktop-file-validate; do
    command -v "$tool" >/dev/null || missing+=("$tool")
done
if (( ${#missing[@]} )); then
    printf "Missing packaging tools: %s\n" "${missing[*]}" >&2
    exit 1
fi
desktop-file-validate /work/GameUnfold.AppDir/gameunfold.desktop
(cd /appimage-tools; sha256sum -c /work/reports/appimage-tools.sha256)
# Check against the committed expected values too, not only the cache report.
printf '%s  %s\n' ed4ce84f0d9caff66f50bcca6ff6f35aae54ce8135408b3fa33abfc3cb384eb0 /appimage-tools/appimagetool-1.9.1 2fca8b443c92510f1483a883f60061ad09b46b978b2631c807cd873a47ec260d /appimage-tools/runtime-20251108 | sha256sum -c
temp=$(mktemp -d /tmp/gu-image.XXXXXXXX)
trap 'rm -rf -- "$temp"' EXIT
chmod 755 "$temp"
cd "$temp"
cp /appimage-tools/appimagetool-1.9.1 ./appimagetool
chmod 755 ./appimagetool
./appimagetool --appimage-extract > /dev/null
cp -a /work/GameUnfold.AppDir "$temp/GameUnfold.AppDir"
# Required AppImage metadata and icon, independent of host desktop integration.
ln -s gameunfold.svg "$temp/GameUnfold.AppDir/.DirIcon"
revision=$(cat /work/reports/source-revision.txt)
[[ "$revision" =~ ^[0-9a-f]{40}$ ]]
name="GameUnfold-development-${revision:0:12}-x86_64.AppImage"
ARCH=x86_64 VERSION="${revision:0:12}" "$temp/squashfs-root/AppRun" --runtime-file /appimage-tools/runtime-20251108 "$temp/GameUnfold.AppDir" "$temp/$name"
test -s "$temp/$name"
chmod 755 "$temp/$name"
mkdir "$temp/check" "$temp/home"
chown nobody "$temp/check" "$temp/home"
cd "$temp/check"
runuser -u nobody -- "$temp/$name" --appimage-extract > /dev/null
runuser -u nobody -- env HOME="$temp/home" QT_QPA_PLATFORM=offscreen "$temp/check/squashfs-root/AppRun" --portable-smoke | tee /work/reports/appimage-extracted-smoke.txt
runuser -u nobody -- env HOME="$temp/home" QT_QPA_PLATFORM=offscreen APPIMAGE_EXTRACT_AND_RUN=1 "$temp/$name" --portable-smoke | tee /work/reports/appimage-runtime-smoke.txt
mkdir /work/image
cp "$temp/$name" /work/image/
(cd /work/image; sha256sum "$name" > SHA256SUMS; sha256sum -c SHA256SUMS)
cp /work/image/SHA256SUMS /work/reports/appimage-payload.sha256
printf 'Image: %s\nBytes: %s\nPASS: extracted and extract-and-run smoke without network or FUSE\nUnsigned development build; no public distribution.\n' "$name" "$(stat -c %s "/work/image/$name")" | tee /work/reports/appimage-report.txt
