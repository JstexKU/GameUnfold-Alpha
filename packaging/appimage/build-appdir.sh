#!/usr/bin/env bash
set -euo pipefail
export LC_ALL=C.UTF-8
test "$(id -u)" = 0
. /etc/os-release
test "$ID" = ubuntu && test "$VERSION_ID" = 24.04
# Called after the successful baseline probe in the same container.
app=/work/GameUnfold.AppDir
mkdir -p "$app/usr/"{bin,lib,share/gameunfold}
cp -L /usr/bin/python3.12 "$app/usr/bin/"
cp -a /usr/lib/python3.12 "$app/usr/lib/"
site="$app/usr/lib/python3.12/site-packages"
mkdir -p "$site"
# Match the exact Essentials release that passed the baseline.
# Exclude Addons, WebEngine and PDF; apply reviewed staged pruning below.
export PIP_NO_INDEX=1 PIP_FIND_LINKS="$(cat /tmp/gu-wheelhouse-path)"
qt=$(/tmp/gu-venv/bin/python -c 'from PySide6.QtCore import qVersion; print(qVersion())')
/tmp/gu-venv/bin/python -m pip install --disable-pip-version-check --target "$site" "PySide6-Essentials==$qt"
/tmp/gu-venv/bin/python -m pip install --disable-pip-version-check --no-deps --target "$site" /tmp/gu-app-wheel/gameunfold-*.whl
cp /usr/lib/python3/dist-packages/libtorrent.cpython-312-*.so "$site/"
# Verify the exact staged distribution set and omit only the known orphan PDF plugin.
python3 /tmp/gu-source/packaging/qt-audit/prepare-native-project.py verify "$site"
test ! -e "$site/PySide6/Qt/plugins/imageformats/libqpdf.so"
python3 /tmp/gu-source/packaging/appimage/prune-qt.py "$site" "$PIP_FIND_LINKS" /work/reports/qt-pruning.json
install -Dm644 /tmp/gu-source/LICENSE "$app/usr/share/licenses/gameunfold/LICENSE"
cmp /tmp/gu-source/LICENSE "$app/usr/share/licenses/gameunfold/LICENSE"
cp /tmp/gu-source/packaging/appimage/qt-pruning-manifest.json "$app/usr/share/gameunfold/"
# Preserve actual dependency SONAMEs, never copy glibc/loader or GPU
# implementation libraries. This is a conservative experimental closure.
python3 - "$app" <<'PY'
import pathlib
import re
import shutil
import subprocess
import sys

root = pathlib.Path(sys.argv[1])
lib = root / "usr/lib"
site = lib / "python3.12/site-packages"
exclude = re.compile(r"^(ld-linux|lib(c|m|pthread|dl|rt|resolv|util|anl|nss_[^.]*)\.so|lib(GL|EGL|GLES|GLX|GLdispatch|vulkan|drm|gbm))")
seeds = [root / "usr/bin/python3.12"]
seeds += list((lib / "python3.12/lib-dynload").glob("*.so"))
for name in ("QtCore", "QtGui", "QtWidgets", "QtSvg", "QtNetwork"):
    seeds.extend((site / "PySide6").glob(name + "*.so"))
seeds += list(site.glob("libtorrent*.so"))
for name in ("libarchive.so.13", "libSDL2-2.0.so.0"):
    seeds.append(pathlib.Path("/usr/lib/x86_64-linux-gnu") / name)
seeds += list((site / "PySide6/Qt/plugins/platforms").glob("libqoffscreen.so"))
seeds += list((site / "PySide6/Qt/plugins/platforms").glob("libqxcb.so"))
seeds += list((site / "PySide6/Qt/plugins/imageformats").glob("*.so"))
missing = []
for seed in seeds:
    result = subprocess.check_output(["ldd", str(seed)], text=True)
    unresolved = [line.strip() for line in result.splitlines() if "=> not found" in line]
    if unresolved:
        missing.extend(f"{seed.name}: {line}" for line in unresolved)
    for line in result.splitlines():
        parts = line.split()
        if len(parts) < 3 or parts[1] != "=>":
            continue
        name, source = parts[0], pathlib.Path(parts[2])
        if exclude.match(name) or not source.is_absolute() or source.is_relative_to(root):
            continue
        target = lib / name
        if not target.exists():
            shutil.copy2(source.resolve(), target)
if missing:
    raise RuntimeError("Unresolved AppDir native dependencies:\n" + "\n".join(sorted(set(missing))))
for name in ("libarchive.so.13", "libSDL2-2.0.so.0"):
    shutil.copy2((pathlib.Path("/usr/lib/x86_64-linux-gnu") / name).resolve(), lib / name)
PY
cp /portable/AppRun "$app/AppRun"
chmod 755 "$app/AppRun"
cp /portable/smoke.py /portable/bootstrap.py "$app/usr/share/gameunfold/"
# Fixed acceptance entrypoints are included in this private development image.
install -Dm644 /tmp/gu-source/tests/managed_umu_smoke.py "$app/usr/share/gameunfold/acceptance/managed_umu_smoke.py"
install -Dm644 /tmp/gu-source/tests/managed_umu_runtime.py "$app/usr/share/gameunfold/acceptance/managed_umu_runtime.py"
cp /tmp/gu-source/packaging/linux/gameunfold.desktop "$app/"
cp /tmp/gu-source/src/gameunfold/assets/gameunfold.svg "$app/"
test ! -e "$site/PySide6/QtWebEngineCore.abi3.so"
# Do not retain build-machine symlinks in the Python standard library.
find "$app" -type l -print > /work/reports/appdir-links.txt
du -sh "$app" | tee /work/reports/appdir-size.txt
# The host mktemp work mount is private (0700). Do not widen its
# permissions: copy the finished payload into an accessible container-local
# directory and verify that nobody can traverse and execute it.
relocated=$(mktemp -d /tmp/gu-relocation.XXXXXXXX)
trap 'rm -rf -- "$relocated"' EXIT
chmod 755 "$relocated"
cp -a "$app" "$relocated/Relocated.AppDir"
runuser -u nobody -- test -x "$relocated/Relocated.AppDir/AppRun"
runuser -u nobody -- env HOME=/tmp/gu-probe-home QT_QPA_PLATFORM=offscreen "$relocated/Relocated.AppDir/AppRun" --portable-smoke | tee /work/reports/appdir-smoke.txt
