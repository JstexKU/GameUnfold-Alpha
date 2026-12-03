#!/usr/bin/env bash
# Network-enabled preparation of a disposable graphics-equipped test image.
set -euo pipefail
export LC_ALL=C
snapshot=${1:?snapshot required}
[[ "$snapshot" =~ ^[0-9]{4}/[0-9]{2}/[0-9]{2}$ ]]
test "$(id -u)" = 0
test -f /run/.containerenv
. /etc/os-release
test "$ID" = arch
cache="/snapshot-cache/${snapshot//\//-}"
(cd "$cache"; sha256sum -c SHA256SUMS)
pacman-key --init
pacman-key --populate archlinux
mkdir -p /var/lib/pacman/sync /fixture-cache
for repo in core extra multilib; do
  cp "$cache/$repo.db" "/var/lib/pacman/sync/$repo.db"
done
cat > /tmp/gu-fixture.conf <<EOF
[options]
Architecture = x86_64
SigLevel = Required DatabaseOptional TrustedOnly
LocalFileSigLevel = Required TrustedOnly
CacheDir = /fixture-cache
CacheDir = /bundle/repository
[core]
Server = https://archive.archlinux.org/repos/$snapshot/\$repo/os/\$arch
[extra]
Server = https://archive.archlinux.org/repos/$snapshot/\$repo/os/\$arch
[multilib]
Server = https://archive.archlinux.org/repos/$snapshot/\$repo/os/\$arch
EOF
p=(pacman --config /tmp/gu-fixture.conf)
# Full alignment with the pinned snapshot is permitted ONLY in this
# throwaway fixture, before the installation baseline is recorded.
# No host package DB or host devices are mounted.
for attempt in 1 2 3; do
  if "${p[@]}" -Suu --needed --noconfirm mesa lib32-mesa vulkan-swrast lib32-vulkan-swrast vulkan-icd-loader lib32-vulkan-icd-loader; then
    break
  fi
  test "$attempt" -lt 3 || exit 1
  sleep "$((attempt*5))"
done
"${p[@]}" -T vulkan-driver lib32-vulkan-driver
"${p[@]}" -Q mesa lib32-mesa vulkan-swrast lib32-vulkan-swrast vulkan-icd-loader lib32-vulkan-icd-loader
# The fixture must not already have the application or UMU.
for name in gameunfold umu-launcher; do
  if "${p[@]}" -Q "$name" >/dev/null 2>&1; then
    echo "Unexpected preinstalled $name" >&2; exit 1
  fi
done
"${p[@]}" -Q > /output/fixture-baseline.txt
rm -f /tmp/gu-fixture.conf
# Remove snapshot sync databases from the image; the offline test uses only its own repo.
rm -f /var/lib/pacman/sync/{core,extra,multilib}.db
echo "Graphics fixture prepared from snapshot $snapshot"
