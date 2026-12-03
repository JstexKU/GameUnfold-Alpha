#!/usr/bin/env bash
# Disposable rootless target container only.
set -euo pipefail
test "$(id -u)" = 0
. /etc/os-release
cd /artifacts
sha256sum -c SHA256SUMS
case "$ID:$VERSION_ID" in
  ubuntu:24.04)
    export DEBIAN_FRONTEND=noninteractive
    rm -f /etc/apt/apt.conf.d/docker-clean
    apt-get update
    packages=(gameunfold_*_amd64.deb)
    test "${#packages[@]}" = 1
    # Minimal images may exclude /usr/share/doc during unpack. Check the
    # actual package first, then retain only this mandatory provenance file.
    revision=$(cat /artifacts/checkout-revision.txt)
    revision_path=/usr/share/doc/gameunfold/source-revision
    dpkg-deb --fsys-tarfile "/artifacts/${packages[0]}" |
      tar -xOf - "./${revision_path#/}" | grep -Fx "$revision"
    echo "dpkg path filters (if configured):"
    grep -nHE '^[[:space:]]*path-(exclude|include)' /etc/dpkg/dpkg.cfg /etc/dpkg/dpkg.cfg.d/* || true
    apt-get install -y --no-install-recommends \
      -o Dpkg::Options::=--path-include=/usr/share/doc/gameunfold \
      -o "Dpkg::Options::=--path-include=$revision_path" \
      "/artifacts/${packages[0]}" python3-libtorrent python3-pytest
    test "$(dpkg-query -W -f='${Status}' gameunfold)" = 'install ok installed'
    grep -Fx "$revision" "$revision_path"
    dpkg-query -S "$revision_path" | grep -Fx "gameunfold: $revision_path"
    dpkg-query -W python3-libtorrent
    ;;
  fedora:44)
    packages=(gameunfold-*.x86_64.rpm)
    test "${#packages[@]}" = 1
    dnf --setopt=keepcache=True install -y --setopt=install_weak_deps=False shadow-utils util-linux \
      "/artifacts/${packages[0]}" rb_libtorrent-python3 python3-pytest
    rpm -q gameunfold rb_libtorrent-python3
    grep -Fx "$(cat /artifacts/checkout-revision.txt)" /opt/gameunfold/source-revision
    ;;
  *) echo "Unsupported target $ID:$VERSION_ID" >&2; exit 1 ;;
esac
useradd -m -s /bin/sh gu-test
# Verify the actual binding provenance before the offline target is committed.
runuser -u gu-test -- /usr/bin/python3 -I -B -c '
import sys
sys.path.insert(0, "/opt/gameunfold/python")
from gameunfold.downloads.engine import binding
print(binding().__file__)
'
