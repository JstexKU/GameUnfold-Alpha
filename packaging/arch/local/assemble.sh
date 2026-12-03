#!/usr/bin/env bash
# Assemble a private unsigned development archive from an already populated local cache.
set -euo pipefail
umask 077
[[ "$#" = 3 || "$#" = 4 ]] || { echo "Usage: bash assemble.sh LOCK TRUSTED_SHA256 NEW_OUTPUT_DIRECTORY [--fetch-missing]" >&2; exit 2; }
mode=${4:---cache-only}
case "$mode" in --cache-only|--fetch-missing) ;; *) exit 2;; esac
test "$(id -u)" != 0
lock=$(realpath -- "$1")
pin=$2
[[ "$pin" =~ ^[a-f0-9]{64}$ ]]
test -f "$lock" && test ! -L "$1"
out=$(realpath -m -- "$3")
[[ "$out" != *:* && "$out" != *" "* ]]
test ! -e "$out" && test ! -L "$out"
here=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
repo=$(cd -- "$here/../../.." && pwd)
scripts="$repo/packaging/arch/offline"
git -C "$repo" diff --quiet
git -C "$repo" diff --cached --quiet
for tool in python3 podman flock makepkg zstd sha256sum; do command -v "$tool" >/dev/null; done
test "$(podman info --format '{{.Host.Security.Rootless}}')" = true
image=dockerhub.timeweb.cloud/library/archlinux:base

cache="$HOME/.cache/gameunfold-ci/arch-offline"
test ! -L "$cache"
mkdir -p "$cache"
exec 9>"$cache/lock"
flock -n 9 || { echo "Offline CI or another operator owns the cache lock" >&2; exit 2; }
mkdir -- "$out"
work=$(mktemp -d "$out/.assembly.XXXXXXXX")
trap 'rm -rf -- "$work"' EXIT
trap 'exit 130' INT
trap 'exit 143' TERM
mkdir "$work/plan"
cp -- "$lock" "$work/acquisition-lock.json"
lock="$work/acquisition-lock.json"
python3 "$here/lock-plan.py" "$lock" "$pin" "$work/plan"
workdir="$work/plan"
snapshot=$(cat "$workdir/snapshot.txt")
cache_dir="$cache/${snapshot//\//-}/packages"
rc=0
python3 "$here/cache-status.py" "$lock" "$pin" "$cache_dir" > "$work/cache-before.json" || rc=$?
case "$rc" in
  0) echo "PASS: complete hash-matched cache; no package downloads" ;;
  3) test "$mode" = --fetch-missing || { echo "Missing cache files; retry with --fetch-missing" >&2; exit 2; } ;;
  4) echo "Invalid cache files; inspect the following report and quarantine manually:" >&2; cat "$work/cache-before.json" >&2; exit 2 ;;
  *) exit "$rc" ;;
esac
if ! podman image exists "$image"; then
  test "$mode" = --fetch-missing || { echo "Missing local Arch container image" >&2; exit 2; }
  podman pull "$image"
fi
if [[ "$rc" = 3 ]]; then
  echo "Acquiring missing files from the exact locked plan"
  # Do not reuse the host pacman cache in locked acquisition; its bytes may differ.
  podman run --rm --pull=never --security-opt=no-new-privileges -e "GU_DOWNLOAD_JOBS=${GU_DOWNLOAD_JOBS:-4}" -e "GU_PACKAGE_MIRROR=${GU_PACKAGE_MIRROR:-}" -v "$cache:/snapshot-cache:rw" -v "$workdir:/output:rw" -v "$scripts/download.sh:/download.sh:ro" "$image" bash /download.sh "$snapshot"
fi
python3 "$here/cache-status.py" "$lock" "$pin" "$cache_dir" > "$work/cache-after.json" || { cat "$work/cache-after.json" >&2; exit 2; }
common=(--rm --pull=never --network=none --security-opt=no-new-privileges -v "$cache:/snapshot-cache:ro" -v "$workdir:/output:rw")
podman run "${common[@]}" -v "$scripts/verify.sh:/verify.sh:ro" "$image" bash /verify.sh "$snapshot"
(cd "$workdir"; sha256sum -c verified-packages.sha256)
python3 "$scripts/upstream-lock.py" check "$lock" "$pin" "$workdir" --verified
mkdir "$workdir/repository"
podman run "${common[@]}" -v "$scripts/repository.sh:/repository.sh:ro" -v "$workdir/repository:/repository:rw" "$image" bash /repository.sh "$snapshot"
(cd "$workdir"; sha256sum -c repository-report.sha256)
bash "$scripts/prepare-application.sh" "$workdir"
bash "$scripts/finalize-bundle.sh" "$workdir"
(cd "$workdir/archive"; sha256sum -c SHA256SUMS)
cp -- "$workdir/archive-report.txt" "$workdir/repository-report.txt" "$workdir/application-report.txt" "$workdir/archive/"
cp -- "$work/cache-before.json" "$work/cache-after.json" "$workdir/archive/"
cp -- "$lock" "$workdir/archive/acquisition-lock.json"
printf '%s  %s\n' "$pin" acquisition-lock.json > "$workdir/archive/acquisition-lock.sha256"
(cd "$workdir/archive"; sha256sum -c acquisition-lock.sha256)
mv -- "$workdir/archive" "$out/result"
echo "PASS: local unsigned development archive: $out/result"
echo "Do not publish; installation requires an independently trusted application signature."
