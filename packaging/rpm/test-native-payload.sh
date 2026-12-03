#!/usr/bin/env bash
# Real execution from the exact built RPM, on the native runner, not Fedora.
set -euo pipefail
test "$(id -u)" -ne 0
work=$(realpath "${1:?Specify job work directory}")
case "$work" in
  "$RUNNER_TEMP"/gameunfold-rpm.*) ;;
  *) exit 1 ;;
esac
test "$(dirname "$work")" = "$RUNNER_TEMP"
test -d "$work" && test ! -L "$work"
for tool in bsdtar xvfb-run xauth bwrap; do command -v "$tool"; done
python_bin=/usr/bin/python3
"$python_bin" -c 'import sys; assert sys.version_info[:2] == (3, 14)'
(cd "$work/artifacts"; sha256sum -c SHA256SUMS)
shopt -s nullglob
packages=("$work"/artifacts/gameunfold-*.x86_64.rpm)
test "${#packages[@]}" = 1
mkdir "$work/rpm-root" "$work/probes/home-root"
# libarchive reads RPM payloads as filtered cpio archives.
bsdtar -xf "${packages[0]}" -C "$work/rpm-root" --no-same-owner
site="$work/rpm-root/opt/gameunfold/python"
test -f "$site/gameunfold/runners/umu.py"
test "$(cat "$work/rpm-root/opt/gameunfold/source-revision")" = "$(git rev-parse HEAD)"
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
print("RPM payload on native runner:", umu.__file__, flush=True)
sys.argv = [str(script), *sys.argv[3:]]
runpy.run_path(str(script), run_name="__main__")
' "$site" "$work/probes/managed_umu_runtime.py" "$work/probes/home-root" \
  "$work/probes/proton/GE-Proton11-14-x86_64" "$work/probes/game/launch-fixture.exe" --launch-only
echo "PASS: actual RPM payload real Windows execution on native runner."
