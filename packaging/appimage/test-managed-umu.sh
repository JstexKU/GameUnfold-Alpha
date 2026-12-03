#!/usr/bin/env bash
# Test the exact development AppImage, not an installed checkout or AppDir build tree.
set -euo pipefail
test "$(id -u)" -ne 0
work=$(realpath "${1:?Specify job work directory}")
case "$work" in
  "$RUNNER_TEMP"/gameunfold-portable.*) ;;
  *) exit 1 ;;
esac
test "$(dirname "$work")" = "$RUNNER_TEMP"
test -d "$work" && test ! -L "$work"
for tool in python3 xvfb-run xauth Xvfb bwrap makensis curl flock; do
  command -v "$tool"
done
(cd "$work/image"; sha256sum -c SHA256SUMS)
shopt -s nullglob
images=("$work"/image/*.AppImage)
test "${#images[@]}" = 1
test -x "${images[0]}"
fixtures="$work/native-runtime"
mkdir -m 700 "$fixtures" "$fixtures/gui" "$fixtures/home-root" "$fixtures/proton" "$fixtures/game"
cp packaging/flatpak/launch-fixture.nsi "$fixtures/game/"
(cd "$fixtures/game"; makensis launch-fixture.nsi)
test -s "$fixtures/game/launch-fixture.exe"
cache="$HOME/.cache/gameunfold-ci/flatpak-25.08"
mkdir -p "$cache"
(
  exec 9>"$cache/lock"
  flock -w 900 9
  bash packaging/flatpak/prepare-proton.sh "$cache/proton-archives" "$fixtures/proton"
)
bwrap --unshare-user --unshare-pid --ro-bind / / --dev /dev --proc /proc /usr/bin/true
# Do not require host FUSE in CI. The AppImage runtime extracts its own payload.
xvfb-run -a env QT_QPA_PLATFORM=xcb APPIMAGE_EXTRACT_AND_RUN=1 "${images[0]}" \
  --portable-umu-gui "$fixtures/gui"
xvfb-run -a env QT_QPA_PLATFORM=xcb APPIMAGE_EXTRACT_AND_RUN=1 "${images[0]}" \
  --portable-umu-runtime "$fixtures/home-root" "$fixtures/proton/GE-Proton11-14-x86_64" \
  "$fixtures/game/launch-fixture.exe"
test "$(cat "$fixtures/game/launch-result.txt")" = GU_GAMEUNFOLD_LAUNCH_OK
(cd "$work/image"; sha256sum -c SHA256SUMS)
echo "PASS: AppImage real managed UMU GUI and Windows execution."
