#!/usr/bin/env bash
set -euo pipefail
test "$(id -u)" = 0
cd /artifacts
sha256sum -c SHA256SUMS
packages=(gameunfold-*.x86_64.rpm)
test "${#packages[@]}" = 1
package="/artifacts/${packages[0]}"
test "$(rpm -qp --qf '%{NAME}' "$package")" = gameunfold
dnf --setopt=keepcache=True install -y --setopt=install_weak_deps=False shadow-utils util-linux "$package"
test "$(rpm -q --qf '%{VERSION}-%{RELEASE}' gameunfold)" = "$(rpm -qp --qf '%{VERSION}-%{RELEASE}' "$package")"
test -x /usr/bin/gameunfold
test -f /usr/share/applications/gameunfold.desktop
test -f /usr/share/icons/hicolor/scalable/apps/gameunfold.svg
useradd -m -s /bin/sh gu-test
runuser -u gu-test -- sh -ec '
  mkdir -p "$HOME/.config/gameunfold" "$HOME/.local/share/gameunfold"
  echo config-sentinel > "$HOME/.config/gameunfold/ci-sentinel"
  echo data-sentinel > "$HOME/.local/share/gameunfold/ci-sentinel"
'
smoke() {
  runuser -u gu-test -- env QT_QPA_PLATFORM=offscreen /usr/bin/python3 -I -c '
import sys
sys.path.insert(0, "/opt/gameunfold/python")
import importlib.metadata as md
import json
from pathlib import Path
from PySide6.QtCore import qVersion
from PySide6.QtGui import QImage
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtNetwork import QSslSocket
from PySide6.QtWidgets import QApplication, QWidget
from gameunfold.ui.app import application_icon
import PySide6
site = Path("/opt/gameunfold/python")
assert Path(PySide6.__file__).resolve().is_relative_to(site)
names = {d.metadata["Name"].lower().replace("_", "-"): d.version for d in md.distributions(path=[str(site)])}
assert set(names) == {"gameunfold", "pyside6-essentials", "shiboken6"}, names
assert names["pyside6-essentials"] == names["shiboken6"] == qVersion() == "6.12.0"
app = QApplication([])
assert not application_icon().isNull()
manifest = json.loads(Path("/opt/gameunfold/qt-pruning-manifest.json").read_text())
assert len(manifest) == 148 and all(not (site / name).exists() for name in manifest)
assert QSvgRenderer and QSslSocket.supportsSsl()
assert QImage(16, 16, QImage.Format.Format_RGB32).save("/tmp/gu-native-test.png", "PNG")
assert not QImage("/tmp/gu-native-test.png").isNull()
Path("/tmp/gu-native-test.png").unlink()
qt = {line.split()[-1] for line in Path("/proc/self/maps").read_text().splitlines() if "/libQt6" in line and ".so" in line}
assert qt and all(Path(name).resolve().is_relative_to(site) for name in qt), qt
print("PASS: installed Essentials-only Qt GUI, SVG, PNG and SSL")
widget = QWidget()
widget.show()
app.processEvents()
assert widget.isVisible()
'
  status=0
  runuser -u gu-test -- env QT_QPA_PLATFORM=offscreen timeout 12s /usr/bin/gameunfold || status=$?
  test "$status" = 124
}
preserved() {
  grep -qx config-sentinel /home/gu-test/.config/gameunfold/ci-sentinel
  grep -qx data-sentinel /home/gu-test/.local/share/gameunfold/ci-sentinel
}
smoke
# Only CI containers with independently supplied fixtures run this real runtime probe.
if [[ "${1:-}" == --managed-umu ]]; then
  test -s /probes/alpha-container-umu-gui.py
  test -s /probes/managed_umu_runtime.py
  dnf --setopt=keepcache=True install -y --setopt=install_weak_deps=False \
    xorg-x11-server-Xvfb xorg-x11-xauth bubblewrap curl ca-certificates xz zstd vulkan-loader
  # Print actual unresolved ELF dependencies instead of Qt's generic cursor hint.
  plugin=/opt/gameunfold/python/PySide6/Qt/plugins/platforms/libqxcb.so
  test -f "$plugin"
  ldd "$plugin" | tee /tmp/gu-rpm-xcb-ldd.txt
  if grep -F 'not found' /tmp/gu-rpm-xcb-ldd.txt; then
    echo "Missing dependencies of installed Qt XCB plugin" >&2
    exit 1
  fi
  runuser -u gu-test -- xvfb-run -a env QT_QPA_PLATFORM=xcb QT_DEBUG_PLUGINS=1 \
    /usr/bin/python3 -I -c '
import sys
sys.path.insert(0, "/opt/gameunfold/python")
from PySide6.QtWidgets import QApplication
app = QApplication([])
assert app.platformName() == "xcb"
print("PASS: RPM installed Qt XCB platform startup.")
'
  # Keep the ordinary package lifecycle sentinel home separate from the probes.
  runtime=$(mktemp -d /tmp/gu-rpm-umu.XXXXXXXX)
  mkdir "$runtime/gui" "$runtime/home-root" "$runtime/game" "$runtime/proton"
  cp /probes/game/launch-fixture.exe "$runtime/game/"
  cp -a /probes/proton/GE-Proton11-14-x86_64 "$runtime/proton/"
  chown -R gu-test:gu-test "$runtime"
  probe() {
    local script=$1
    shift
    runuser -u gu-test -- xvfb-run -a env QT_QPA_PLATFORM=xcb /usr/bin/python3 -I -B -c '
import runpy
import sys
from pathlib import Path
site = Path("/opt/gameunfold/python")
script = Path(sys.argv[1])
sys.path[:0] = [str(site), str(script.parent)]
import gameunfold.runners.umu as umu
assert Path(umu.__file__).resolve().is_relative_to(site), umu.__file__
print("RPM-installed UMU backend:", umu.__file__, flush=True)
sys.argv = [str(script), *sys.argv[2:]]
runpy.run_path(str(script), run_name="__main__")
' "/probes/$script" "$@"
  }
  probe alpha-container-umu-gui.py "$runtime/gui"
  echo "PASS: RPM installed package UMU security pause and explicit system selection."
  # Classify only the observed nested proc mount restriction; other failures stay fatal.
  if ! runuser -u gu-test -- sh -c 'command -v umu-run >/dev/null'; then
    echo "BLOCKED: Fedora container system UMU absent; native RPM payload runtime required."
  elif namespace_log=$(LC_ALL=C runuser -u gu-test -- bwrap --unshare-user --unshare-pid \
      --ro-bind / / --dev /dev --proc /proc /usr/bin/true 2>&1); then
    probe managed_umu_runtime.py "$runtime/home-root" \
      "$runtime/proton/GE-Proton11-14-x86_64" "$runtime/game/launch-fixture.exe" --launch-only
    echo "PASS: RPM installed package real system UMU Windows execution."
  elif [[ "$namespace_log" == "bwrap: Can't mount proc on /newroot/proc: Operation not permitted" ||
          "$namespace_log" == "bwrap: Can't mount proc on /proc: Operation not permitted" ]]; then
    printf '%s\n' "$namespace_log"
    echo "BLOCKED: Fedora container nested proc mount; native RPM payload runtime required."
  else
    printf '%s\n' "$namespace_log" >&2
    exit 1
  fi
  rm -rf -- "$runtime"
fi
dnf --setopt=keepcache=True reinstall -y "$package"
preserved
smoke
# A distinct packaging revision is built from the same source, never published.
(cd /upgrade; sha256sum -c SHA256SUMS)
upgrades=(/upgrade/gameunfold-*.ci1.x86_64.rpm)
test "${#upgrades[@]}" = 1
old=$(rpm -q --qf '%{VERSION}-%{RELEASE}' gameunfold)
new=$(rpm -qp --qf '%{VERSION}-%{RELEASE}' "${upgrades[0]}")
test "$new" = "$old.ci1"
test ! -e /opt/gameunfold/ci-upgrade-marker
dnf --setopt=keepcache=True upgrade -y "${upgrades[0]}"
test "$(rpm -q --qf '%{VERSION}-%{RELEASE}' gameunfold)" = "$new"
python3 -c 'from pathlib import Path; assert Path("/opt/gameunfold/source-revision").read_bytes() == Path("/opt/gameunfold/ci-upgrade-marker").read_bytes()'
preserved
smoke
dnf remove -y --setopt=clean_requirements_on_remove=False gameunfold
if rpm -q gameunfold; then exit 1; fi
test ! -e /opt/gameunfold/ci-upgrade-marker
test ! -e /usr/bin/gameunfold
test ! -e /opt/gameunfold/python/gameunfold
test ! -e /opt/gameunfold/qt-pruning-manifest.json
test ! -e /usr/share/applications/gameunfold.desktop
preserved
dnf --setopt=keepcache=True install -y --setopt=install_weak_deps=False "$package"
preserved
smoke
echo "RPM installation, reinstall, synthetic revision upgrade, removal and recovery passed"
