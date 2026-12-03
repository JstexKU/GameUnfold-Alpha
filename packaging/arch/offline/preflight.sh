#!/usr/bin/env bash
# Read-only compatibility check. Never installs packages.
set -euo pipefail
export LC_ALL=C
bundle=${1:?directory containing repository and application required}
mode=${2:---human}
case "$mode" in --human|--plan) ;; *) exit 1;; esac
bundle=$(cd -- "$bundle" && pwd)
test "$(uname -m)" = x86_64
. /etc/os-release
case "$ID" in arch|cachyos) ;; *) echo "Unsupported distribution: $ID" >&2; exit 2;; esac
# Paths appear in a pacman configuration file; reject ambiguous characters.
[[ "$bundle" =~ ^/[A-Za-z0-9._/+:-]+$ ]]
repo="$bundle/repository"
app="$bundle/application"
(cd "$repo"; sha256sum -c SHA256SUMS >/dev/null)
(cd "$app"; sha256sum -c SHA256SUMS >/dev/null)
shopt -s nullglob
packages=("$app"/gameunfold-*-1-x86_64.pkg.tar.zst)
test "${#packages[@]}" = 1
package="${packages[0]}"
test -f "$package" && test ! -L "$package"
metadata=$(bsdtar -xOf "$package" .PKGINFO)
test "$(awk -F' = ' '$1=="pkgname" {print $2}' <<< "$metadata")" = gameunfold
test "$(awk -F' = ' '$1=="arch" {print $2}' <<< "$metadata")" = x86_64
mapfile -t requirements < <(awk -F' = ' '$1=="depend" {print $2}' <<< "$metadata")
test "${#requirements[@]}" -gt 0
printf '%s\n' "${requirements[@]}" | grep -qx umu-launcher
abi=$(cat "$app/python-abi.txt")
[[ "$abi" =~ ^[0-9]+\.[0-9]+$ ]]
work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
mkdir -p "$work/db" "$work/cache"
# Copy the real installed-package database, not the sync databases.
# No host lock or database mutation; abort if a transaction is active.
test ! -e /var/lib/pacman/db.lck || { echo "Another pacman transaction is active" >&2; exit 2; }
cp -a /var/lib/pacman/local "$work/db/local"
test ! -e /var/lib/pacman/db.lck || exit 2
cat > "$work/pacman.conf" <<EOF
[options]
Architecture = x86_64
SigLevel = Required DatabaseOptional TrustedOnly
LocalFileSigLevel = Required TrustedOnly
[gameunfold-offline]
Server = file://$repo
EOF
p=(pacman --config "$work/pacman.conf" --dbpath "$work/db" --cachedir "$work/cache" --logfile "$work/pacman.log")
mkdir -p "$work/db/sync"
cp -- "$repo/gameunfold-offline.db.tar.gz" "$work/db/sync/gameunfold-offline.db"
if ! "${p[@]}" -T vulkan-driver lib32-vulkan-driver; then
  echo "Host Vulkan providers required; no drivers will be installed" >&2
  exit 2
fi
# libalpm reads the local sync database directly; no privileged refresh needed.
"${p[@]}" -Sl gameunfold-offline >/dev/null
# Existing dependencies satisfying the application need not be selected again.
missing=()
for requirement in "${requirements[@]}"; do
  if ! "${p[@]}" -T "$requirement" >/dev/null; then missing+=("$requirement"); fi
done
: > "$work/plan"
if (( ${#missing[@]} )); then
  if ! "${p[@]}" -Sp --needed --noconfirm --print-format '%n|%v' "${missing[@]}" > "$work/plan"; then
    echo "Local dependency transaction cannot be resolved" >&2
    exit 2
  fi
fi
while IFS='|' read -r name version extra; do
  [[ -z "$extra" && "$name" =~ ^[a-z0-9@._+:-]+$ && -n "$version" ]]
  if "${p[@]}" -Q "$name" >/dev/null 2>&1; then
    echo "Refusing changes to installed dependency: $name" >&2
    exit 2
  fi
  case "$name" in mesa|lib32-mesa|nvidia*|lib32-nvidia*|vulkan-*|lib32-vulkan-*)
    echo "Refusing graphics package: $name" >&2; exit 2;;
  esac
done < "$work/plan"
# Require the actual host Python ABI if installed, otherwise planned Python ABI.
if installed=$("${p[@]}" -Q python 2>/dev/null); then
  python_version=${installed#python }
else
  python_version=$(awk -F'|' '$1=="python" {print $2}' "$work/plan")
fi
[[ "$python_version" =~ ^([0-9]+:)?([0-9]+\.[0-9]+)\. ]] || exit 2
test "${BASH_REMATCH[2]}" = "$abi" || { echo "Incompatible Python ABI" >&2; exit 2; }
if [[ "$mode" = --plan ]]; then
  cat "$work/plan"
else
  echo "New dependency candidates (no installation):"
  cat "$work/plan"
  echo "Application package: ${package##*/}"
  echo "Preflight passed; actual installation and application signature policy remain separate gates."
fi
