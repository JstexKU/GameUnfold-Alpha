#!/usr/bin/env bash
set -euo pipefail
snapshot=${1:-2026/11/26}
[[ "$snapshot" =~ ^[0-9]{4}/[0-9]{2}/[0-9]{2}$ ]]
test "$(date -d "${snapshot//\//-}" +%Y/%m/%d)" = "$snapshot"
test "$(id -u)" != 0
export XDG_RUNTIME_DIR="/run/user/$(id -u)"
export DBUS_SESSION_BUS_ADDRESS="unix:path=$XDG_RUNTIME_DIR/bus"
test "$(podman info --format '{{.Host.Security.Rootless}}')" = true
scripts=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
lock=${GU_UPSTREAM_LOCK:-}
lock_sha=${GU_UPSTREAM_LOCK_SHA256:-}
if [[ -n "$lock" || -n "$lock_sha" ]]; then
  test -n "$lock" && test -n "$lock_sha"
  test -f "$lock" && test ! -L "$lock"
  command -v python3
fi
cache="$HOME/.cache/gameunfold-ci/arch-offline"
mkdir -p "$cache"
exec 9>"$cache/lock"
flock -n 9 || { echo "Offline CI or another prefetch owns the cache lock" >&2; exit 1; }
work=$(mktemp -d "$cache/prefetch.XXXXXXXX")
container="gu-prefetch-$(id -u)-$$"
trap 'podman rm -f "$container" >/dev/null 2>&1 || true; echo "Reports: $work"' EXIT
trap 'exit 130' INT
trap 'exit 143' TERM
image=dockerhub.timeweb.cloud/library/archlinux:base
podman image exists "$image" || podman pull "$image"
common=(--rm --name "$container" --pull=never --security-opt=no-new-privileges -v "$work:/output:rw")
podman run "${common[@]}" -v "$cache:/snapshot-cache:rw" -v "$scripts/resolve.sh:/resolve.sh:ro" "$image" bash /resolve.sh "$snapshot"
if [[ -n "$lock" ]]; then
  python3 "$scripts/upstream-lock.py" check "$lock" "$lock_sha" "$work"
fi
host=()
if [[ -d /var/cache/pacman/pkg ]]; then host=(-v /var/cache/pacman/pkg:/host-pkg-cache:ro); fi
podman run "${common[@]}" "${host[@]}" -e "GU_DOWNLOAD_JOBS=${GU_DOWNLOAD_JOBS:-4}" -e "GU_PACKAGE_MIRROR=${GU_PACKAGE_MIRROR:-}" -v "$cache:/snapshot-cache:rw" -v "$scripts/download.sh:/download.sh:ro" "$image" bash /download.sh "$snapshot"
podman run "${common[@]}" --network=none -v "$cache:/snapshot-cache:ro" -v "$scripts/verify.sh:/verify.sh:ro" "$image" bash /verify.sh "$snapshot"
(cd "$work"; sha256sum -c verified-packages.sha256)

if [[ -n "$lock" ]]; then
  python3 "$scripts/upstream-lock.py" check "$lock" "$lock_sha" "$work" --verified
fi
