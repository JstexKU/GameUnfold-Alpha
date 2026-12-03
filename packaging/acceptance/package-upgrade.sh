#!/usr/bin/env bash
# Run only inside disposable target container.
set -euo pipefail
test "$(id -u)" = 0
. /etc/os-release
cd /work
for phase in old new; do
  (cd "$phase"; sha256sum -c SHA256SUMS)
done
old_revision=$(cat old/revision.txt)
new_revision=$(cat new/revision.txt)
test "$old_revision" != "$new_revision"
runtime_hash=$(cat new/runtime.sha256)
case "$ID:$VERSION_ID" in
  ubuntu:24.04)
    export DEBIAN_FRONTEND=noninteractive
    rm -f /etc/apt/apt.conf.d/docker-clean
    apt-get update
    old=(/work/old/*.deb)
    new=(/work/new/*.deb)
    test "${#old[@]}" = 1 && test "${#new[@]}" = 1
    old_version=$(dpkg-deb -f "${old[0]}" Version)
    new_version=$(dpkg-deb -f "${new[0]}" Version)
    dpkg --compare-versions "$new_version" gt "$old_version"
    provenance=/usr/share/doc/gameunfold/source-revision
    apt_install() {
      apt-get install -y --no-install-recommends \
        -o Dpkg::Options::=--path-include=/usr/share/doc/gameunfold \
        -o "Dpkg::Options::=--path-include=$provenance" "$@"
    }
    apt_install "${old[0]}"
    installed() { dpkg-query -W -f='${Version}' gameunfold; }
    upgrade() { apt_install "${new[0]}"; }
    ;;
  fedora:44)
    old=(/work/old/*.rpm)
    new=(/work/new/*.rpm)
    test "${#old[@]}" = 1 && test "${#new[@]}" = 1
    old_version=$(rpm -qp --qf '%{VERSION}-%{RELEASE}' "${old[0]}")
    new_version=$(rpm -qp --qf '%{VERSION}-%{RELEASE}' "${new[0]}")
    test "$new_version" = "$old_version.ci1"
    provenance=/opt/gameunfold/source-revision
    dnf --setopt=keepcache=True install -y --setopt=install_weak_deps=False \
      shadow-utils util-linux "${old[0]}"
    installed() { rpm -q --qf '%{VERSION}-%{RELEASE}' gameunfold; }
    upgrade() { dnf --setopt=keepcache=True upgrade -y "${new[0]}"; }
    ;;
  *) exit 1 ;;
esac
test "$(installed)" = "$old_version"
grep -Fx "$old_revision" "$provenance"
useradd -m -s /bin/sh gu-test
probe() {
  runuser -u gu-test -- env HOME=/home/gu-test QT_QPA_PLATFORM=offscreen \
    XDG_DATA_HOME=/home/gu-test/upgrade-fixture/data \
    XDG_CONFIG_HOME=/home/gu-test/upgrade-fixture/config \
    XDG_STATE_HOME=/home/gu-test/upgrade-fixture/state \
    XDG_CACHE_HOME=/home/gu-test/upgrade-fixture/cache \
    /usr/bin/python3 -I -B -c '
import runpy
import sys
sys.path.insert(0, "/opt/gameunfold/python")
sys.argv = ["/work/package-upgrade.py", *sys.argv[1:]]
runpy.run_path(sys.argv[0], run_name="__main__")
' "$1" "$runtime_hash"
}
probe seed
upgrade
test "$(installed)" = "$new_version"
grep -Fx "$new_revision" "$provenance"
probe verify
