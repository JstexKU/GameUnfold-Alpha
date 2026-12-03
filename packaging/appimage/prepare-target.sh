#!/usr/bin/env bash
# Prepare the target-side graphics ABI and basic system fonts in a disposable container.
set -euo pipefail
export LC_ALL=C
test "$(id -u)" = 0
. /etc/os-release
test "$ID" = "$1"
case "$ID" in
    ubuntu)
        test "$VERSION_ID" = 24.04
        export DEBIAN_FRONTEND=noninteractive
        apt-get update
        apt-get install -y --no-install-recommends libgl1 libegl1 fontconfig fonts-dejavu-core ca-certificates
        dpkg-query -W -f='${Package}\t${Version}\n'
        ;;
    fedora)
        test "$VERSION_ID" = 44
        dnf -y --setopt=install_weak_deps=False install libglvnd-glx libglvnd-egl fontconfig dejavu-sans-fonts ca-certificates
        rpm -qa | sort
        ;;
    arch)
        # Avoid a partial upgrade in this disposable rolling-release target.
        pacman -Syu --noconfirm --needed libglvnd fontconfig ttf-dejavu ca-certificates
        pacman -Q
        ;;
    *) exit 1 ;;
esac
for executable in python python3 python3.12 gameunfold; do
    if command -v "$executable"; then
        echo "Unexpected installed executable: $executable" >&2
        exit 1
    fi
done
test -s /etc/fonts/fonts.conf
font=$(fc-match -f "%{file}" sans-serif)
test -n "$font" && test -r "$font"
printf "System font: %s\n" "$font"
echo "PASS: target graphics ABI and fonts prepared, no Python or GameUnfold installed"
