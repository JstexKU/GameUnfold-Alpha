#!/usr/bin/env bash
set -euo pipefail
export LC_ALL=C
test "$(id -u)" = 0
. /etc/os-release
test "$ID" = arch
test "$(uname -m)" = x86_64
snapshot=${1:?Specify Arch Linux Archive snapshot YYYY/MM/DD}
[[ "$snapshot" =~ ^[0-9]{4}/[0-9]{2}/[0-9]{2}$ ]]
test "$(date -d "${snapshot//\//-}" +%Y/%m/%d)" = "$snapshot"
mkdir -p /tmp/gu-resolve/db/local /tmp/gu-resolve/root /tmp/gu-resolve/cache /output
cat > /tmp/gu-resolve/pacman.conf <<EOF
[options]
Architecture = x86_64
SigLevel = Required DatabaseOptional
LocalFileSigLevel = Required
GPGDir = /etc/pacman.d/gnupg
[core]
Server = https://archive.archlinux.org/repos/$snapshot/\$repo/os/\$arch
[extra]
Server = https://archive.archlinux.org/repos/$snapshot/\$repo/os/\$arch
[multilib]
Server = https://archive.archlinux.org/repos/$snapshot/\$repo/os/\$arch
EOF
p=(pacman --config /tmp/gu-resolve/pacman.conf --root /tmp/gu-resolve/root --dbpath /tmp/gu-resolve/db --cachedir /tmp/gu-resolve/cache --logfile /tmp/gu-resolve/pacman.log)
pacman-key --init
pacman-key --populate archlinux
cache="/snapshot-cache/${snapshot//\//-}"
mkdir -p "$cache"
if (cd "$cache" && test -s SHA256SUMS && sha256sum -c SHA256SUMS && test -s core.db && test -s extra.db && test -s multilib.db); then
  echo "Using cached snapshot $snapshot"
  mkdir -p /tmp/gu-resolve/db/sync
  cp "$cache"/*.db /tmp/gu-resolve/db/sync/
else
  for attempt in 1 2 3 4 5; do
    if "${p[@]}" -Sy --noconfirm; then break; fi
    test "$attempt" -lt 5 || exit 1
    sleep "$((attempt * 5))"
  done
  for repo in core extra multilib; do
    test -s "/tmp/gu-resolve/db/sync/$repo.db"
    cp "/tmp/gu-resolve/db/sync/$repo.db" "$cache/$repo.db"
  done
  (cd "$cache"; sha256sum core.db extra.db multilib.db > SHA256SUMS.tmp; mv SHA256SUMS.tmp SHA256SUMS)
fi
targets=('python>=3.12' 'pyside6>=6.8' shiboken6 qt6-svg qt6-wayland umu-launcher libtorrent-rasterbar)
printf '%s\n' "${targets[@]}" > /output/targets.txt
"${p[@]}" -Sp --noconfirm --print-format '%r|%n|%v|%l' "${targets[@]}" | tee /output/dependencies.txt
test -s /output/dependencies.txt
"${p[@]}" -Sp --noconfirm --print-format '%r|%n|%v|%s' "${targets[@]}" > /output/base-sizes.txt
awk -F'|' 'NF != 4 || $4 !~ /^[0-9]+$/ {bad=1; next} !seen[$1 FS $2 FS $3]++ {n++; total+=$4} END {if(bad || !n || !total) exit 1; printf "%d packages | %.0f bytes | %.2f MiB\n", n,total,total/1048576}' /output/base-sizes.txt | tee /output/base-total.txt
sort -t'|' -k4,4nr /output/base-sizes.txt > /output/base-sizes-ranked.txt
head -n 20 /output/base-sizes-ranked.txt
# Compare an explicit Mesa Vulkan provider selection without changing the baseline.
"${p[@]}" -Si nvidia-utils lib32-nvidia-utils vulkan-swrast lib32-vulkan-swrast umu-launcher > /output/provider-metadata.txt
"${p[@]}" -Sp --noconfirm --print-format '%r|%n|%v|%s' vulkan-swrast lib32-vulkan-swrast "${targets[@]}" > /output/mesa-sizes.txt
awk -F'|' 'NF != 4 || $4 !~ /^[0-9]+$/ {bad=1; next} !seen[$1 FS $2 FS $3]++ {n++; total+=$4} END {if(bad || !n || !total) exit 1; printf "Mesa comparison: %d packages | %.0f bytes | %.2f MiB\n", n,total,total/1048576}' /output/mesa-sizes.txt | tee /output/mesa-total.txt
sort -t'|' -k4,4nr /output/mesa-sizes.txt > /output/mesa-sizes-ranked.txt
head -n 20 /output/mesa-sizes-ranked.txt
cat /output/provider-metadata.txt
# Conditional plan: the host must supply these virtual Vulkan dependencies.
# --assume-installed is used ONLY for print-mode estimation, never installation.
"${p[@]}" -Sp --noconfirm --assume-installed vulkan-driver --assume-installed lib32-vulkan-driver --print-format '%r|%n|%v|%s' "${targets[@]}" > /output/system-driver-sizes.txt
"${p[@]}" -Sp --noconfirm --assume-installed vulkan-driver --assume-installed lib32-vulkan-driver --print-format '%r|%n|%v|%l' "${targets[@]}" > /output/system-driver-dependencies.txt
awk -F'|' 'NF != 4 || $4 !~ /^[0-9]+$/ {bad=1; next} !seen[$1 FS $2 FS $3]++ {n++; total+=$4} END {if(bad || !n || !total) exit 1; printf "System Vulkan providers: %d packages | %.0f bytes | %.2f MiB\n", n,total,total/1048576}' /output/system-driver-sizes.txt | tee /output/system-driver-total.txt
grep -E '\|umu-launcher\|' /output/system-driver-sizes.txt
sort -t'|' -k4,4nr /output/system-driver-sizes.txt > /output/system-driver-ranked.txt
head -n 20 /output/system-driver-ranked.txt
printf '%s\n' vulkan-driver lib32-vulkan-driver > /output/required-host-providers.txt
# Candidate only: keep the production PKGBUILD unchanged until clean installation passes.
minimal=()
for target in "${targets[@]}"; do
  if [[ "$target" != umu-launcher ]]; then minimal+=("$target"); fi
done
"${p[@]}" -Sp --noconfirm --print-format '%r|%n|%v|%s' "${minimal[@]}" > /output/no-umu-sizes.txt
awk -F'|' 'NF != 4 || $4 !~ /^[0-9]+$/ {bad=1; next} !seen[$1 FS $2 FS $3]++ {n++; total+=$4} END {if(bad || !n || !total) exit 1; printf "Without UMU: %d packages | %.0f bytes | %.2f MiB\n", n,total,total/1048576}' /output/no-umu-sizes.txt | tee /output/no-umu-total.txt
sort -t'|' -k4,4nr /output/no-umu-sizes.txt > /output/no-umu-sizes-ranked.txt
head -n 20 /output/no-umu-sizes-ranked.txt
if grep -E '\|umu-launcher\|' /output/no-umu-sizes.txt; then
  echo "UMU remains a transitive dependency"; exit 1
fi
# Mesa implementations are host-owned too. Keep their exact snapshot versions
# as explicit compatibility requirements rather than shipping replacement drivers.
awk -F'|' '$2 == "mesa" || $2 == "lib32-mesa"' /output/system-driver-sizes.txt > /output/host-graphics-packages.txt
awk -F'|' '$2 != "mesa" && $2 != "lib32-mesa"' /output/system-driver-dependencies.txt > /output/bundle-dependencies.txt
awk -F'|' '$2 != "mesa" && $2 != "lib32-mesa"' /output/system-driver-sizes.txt > /output/bundle-sizes.txt
awk -F'|' 'NF != 4 || $4 !~ /^[0-9]+$/ {bad=1; next} !seen[$1 FS $2 FS $3]++ {n++; total+=$4} END {if(bad || !n || !total) exit 1; printf "Bundle excluding host graphics: %d packages | %.0f bytes | %.2f MiB\n", n,total,total/1048576}' /output/bundle-sizes.txt | tee /output/bundle-total.txt
# Refuse unexpected driver implementations rather than silently including them.
if grep -E '\|(nvidia-utils|lib32-nvidia-utils|vulkan-(radeon|intel|nouveau|swrast|virtio)|lib32-vulkan-(radeon|intel|nouveau|swrast|virtio))\|' /output/bundle-dependencies.txt; then
  echo "Unexpected graphics driver in bundle"; exit 1
fi
cat /output/host-graphics-packages.txt
printf '%s\n' "$snapshot" > /output/snapshot.txt
sha256sum /tmp/gu-resolve/db/sync/*.db > /output/repository-db-sha256.txt
(cd /output; sha256sum targets.txt dependencies.txt snapshot.txt repository-db-sha256.txt base-sizes.txt base-total.txt base-sizes-ranked.txt provider-metadata.txt mesa-sizes.txt mesa-total.txt no-umu-sizes.txt no-umu-total.txt mesa-sizes-ranked.txt no-umu-sizes-ranked.txt system-driver-sizes.txt system-driver-dependencies.txt system-driver-total.txt system-driver-ranked.txt required-host-providers.txt host-graphics-packages.txt bundle-dependencies.txt bundle-sizes.txt bundle-total.txt > SHA256SUMS)
