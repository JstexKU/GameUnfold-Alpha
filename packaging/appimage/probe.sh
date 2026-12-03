#!/usr/bin/env bash
# Feasibility only: run in disposable Ubuntu container, never on host.
set -euo pipefail
export LC_ALL=C.UTF-8
export DEBIAN_FRONTEND=noninteractive
test "$(id -u)" = 0
. /etc/os-release
test "$ID" = ubuntu && test "$VERSION_ID" = 24.04
test "$(uname -m)" = x86_64
rm -f /etc/apt/apt.conf.d/docker-clean
apt-get update
apt-get install -y --no-install-recommends binutils ca-certificates python3 python3-venv python3-libtorrent python3-pip libarchive13t64 libglib2.0-0t64 libgssapi-krb5-2 libsdl2-2.0-0 libegl1 libgl1 libxkbcommon0 libdbus-1-3 libfontconfig1 libxcb-cursor0 libxkbcommon-x11-0 libxcb-icccm4 libxcb-keysyms1 libxcb-shape0 libxcb-xinerama0 libxcb-randr0 libxcb-render-util0 libxcb-xfixes0
command -v readelf
mkdir /tmp/gu-source
tar -xf /work/source.tar -C /tmp/gu-source
# Adapt only the extracted build copy so installed wheel metadata matches the payload.
python3 /tmp/gu-source/packaging/qt-audit/prepare-native-project.py prepare /tmp/gu-source
python3 -m venv --system-site-packages /tmp/gu-venv
bash /portable/prepare-wheels.sh
wheelhouse=$(cat /tmp/gu-wheelhouse-path)
export PIP_NO_INDEX=1 PIP_FIND_LINKS="$wheelhouse"
/tmp/gu-venv/bin/python -m pip install --disable-pip-version-check -r /portable/wheel-requirements.txt
# Build once using the locally installed backend; never resolve build dependencies online.
/tmp/gu-venv/bin/python -m pip wheel --no-build-isolation --no-deps --wheel-dir /tmp/gu-app-wheel /tmp/gu-source
/tmp/gu-venv/bin/python -m pip install --disable-pip-version-check --no-deps /tmp/gu-app-wheel/gameunfold-*.whl
# Record the native dependency closure of the actual Qt smoke modules.
qt_dir=$(/tmp/gu-venv/bin/python -c 'from importlib.util import find_spec; print(next(iter(find_spec("PySide6").submodule_search_locations)))')
for library in "$qt_dir"/QtCore*.so "$qt_dir"/QtGui*.so "$qt_dir"/QtWidgets*.so "$qt_dir"/Qt/plugins/platforms/libqoffscreen.so; do
  test -f "$library"
  echo "Native dependencies: $library"
  ldd "$library"
done | tee /work/reports/qt-native-dependencies.txt
if grep -q 'not found' /work/reports/qt-native-dependencies.txt; then
  echo "Missing Qt native dependencies" >&2
  exit 1
fi
# Record direct Qt imports from the source, including any WebEngine/PDF usage.
grep -RhE '(^|[[:space:]])(from|import)[[:space:]]+PySide6' /tmp/gu-source/src/gameunfold --include='*.py' | sort -u > /work/reports/qt-source-imports.txt
cat /work/reports/qt-source-imports.txt
mkdir /tmp/gu-probe-home
chown nobody /tmp/gu-probe-home
runuser -u nobody -- env HOME=/tmp/gu-probe-home QT_QPA_PLATFORM=offscreen /tmp/gu-venv/bin/python -I - <<'PY' | tee /work/reports/abi-probe.txt
import platform
import sys
from importlib.metadata import version
import libtorrent
from PySide6.QtCore import qVersion
from PySide6.QtWidgets import QApplication
from gameunfold.ui import app
from gameunfold.hardware.readiness import discover_readiness

assert sys.version_info >= (3, 12)
q = QApplication([])
assert not app.application_icon().isNull()
checks = {item.key: item for item in discover_readiness()}
for key in ("torrent", "archive", "controller"):
    assert checks[key].status == "found", checks[key]
print("Python:", sys.version)
print("libc:", platform.libc_ver())
print("GameUnfold:", version("gameunfold"))
print("Qt:", qVersion())
print("libtorrent:", libtorrent.__file__)
for item in checks.values():
    print(item)
print("PASS: Ubuntu baseline native imports and non-root Qt smoke")
print("NOT TESTED: relocatable AppDir, AppImage runtime, Flatpak, real UMU/game launch")
PY
dpkg-query -W -f='${Package}\t${Version}\n' > /work/reports/distro-packages.tsv
/tmp/gu-venv/bin/python -m pip freeze > /work/reports/python-packages.txt
