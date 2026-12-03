#!/usr/bin/env bash
# Real execution from the exact built DEB, on the native runner, not Ubuntu.
set -euo pipefail
test "$(id -u)" -ne 0
work=$(realpath "${1:?Specify job work directory}")
case "$work" in
  "$RUNNER_TEMP"/gameunfold-deb.*) ;;
  *) exit 1 ;;
esac
test "$(dirname "$work")" = "$RUNNER_TEMP"
test -d "$work" && test ! -L "$work"
for tool in bsdtar xvfb-run xauth bwrap; do command -v "$tool"; done
if [[ -x "$HOME/.local/bin/python3.12" ]]; then
  python_bin="$HOME/.local/bin/python3.12"
else
  python_bin=$(command -v python3.12)
fi
"$python_bin" -c 'import sys; assert sys.version_info[:2] == (3, 12)'
(cd "$work/artifacts"; sha256sum -c SHA256SUMS)
shopt -s nullglob
packages=("$work"/artifacts/gameunfold_*_amd64.deb)
test "${#packages[@]}" = 1
mkdir "$work/deb-ar" "$work/deb-root" "$work/probes/home-root"
bsdtar -xf "${packages[0]}" -C "$work/deb-ar" --no-same-owner
payloads=("$work"/deb-ar/data.tar.*)
test "${#payloads[@]}" = 1
bsdtar -xf "${payloads[0]}" -C "$work/deb-root" --no-same-owner
site="$work/deb-root/opt/gameunfold/python"
test -f "$site/gameunfold/runners/umu.py"
test "$(cat "$work/deb-root/usr/share/doc/gameunfold/source-revision")" = "$(git rev-parse HEAD)"
bwrap --unshare-user --unshare-pid --ro-bind / / --dev /dev --proc /proc /usr/bin/true
xvfb-run -a env QT_QPA_PLATFORM=xcb "$python_bin" -I -B -c '
import runpy
import sys
from pathlib import Path
site, script = map(Path, sys.argv[1:3])
sys.path[:0] = [str(site), str(script.parent)]
import gameunfold.runners.umu as umu
import PySide6
assert Path(umu.__file__).resolve().is_relative_to(site.resolve()), umu.__file__
assert Path(PySide6.__file__).resolve().is_relative_to(site.resolve()), PySide6.__file__
print("DEB payload on native runner:", umu.__file__, flush=True)
sys.argv = [str(script), *sys.argv[3:]]
runpy.run_path(str(script), run_name="__main__")
' "$site" "$work/probes/managed_umu_runtime.py" "$work/probes/home-root" \
  "$work/probes/proton/GE-Proton11-14-x86_64" "$work/probes/game/launch-fixture.exe" --launch-only
echo "PASS: actual DEB payload real Windows execution on native runner."
