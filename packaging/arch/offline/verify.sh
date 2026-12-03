#!/usr/bin/env bash
set -euo pipefail
export LC_ALL=C
snapshot=${1:?snapshot required}
[[ "$snapshot" =~ ^[0-9]{4}/[0-9]{2}/[0-9]{2}$ ]]
test "$(id -u)" = 0
. /etc/os-release
test "$ID" = arch
cache="/snapshot-cache/${snapshot//\//-}/packages"
cd /output
sha256sum -c SHA256SUMS
test "$(cat snapshot.txt)" = "$snapshot"
rm -f verified-packages.txt verified-packages.sha256
report=$(mktemp /output/.verified.XXXXXXXX)
trap 'rm -f -- "$report"' EXIT
# Fresh container keyring, populated only from the installed Arch distribution.
pacman-key --init
pacman-key --populate archlinux
declare -A seen=()
while IFS='|' read -r repo name version url extra; do
  [[ -z "$extra" && "$repo" =~ ^(core|extra|multilib)$ ]]
  [[ "$name" =~ ^[a-z0-9@._+:-]+$ && -n "$version" ]]
  [[ ! -v 'seen[$name]' ]]
  seen[$name]=1
  file=${url##*/}
  [[ "$file" =~ ^[A-Za-z0-9@._+:-]+\.pkg\.tar\.(zst|xz)$ ]]
  [[ "$url" == "https://archive.archlinux.org/repos/$snapshot/$repo/os/x86_64/$file" ]]
  [[ "$file" == "$name-"* ]]
  expected=$(awk -F'|' -v r="$repo" -v n="$name" -v v="$version" '$1==r && $2==n && $3==v {print $4}' bundle-sizes.txt)
  [[ "$expected" =~ ^[1-9][0-9]*$ ]]
  package="$cache/$file"
  signature="$package.sig"
  for entry in "$package" "$signature"; do
    test -f "$entry" && test ! -L "$entry" && test -s "$entry"
  done
  test "$(stat -c %s "$package")" = "$expected"
  # Require a valid detached signature from a fully or ultimately trusted key.
  status=$(gpg --homedir /etc/pacman.d/gnupg --batch --no-auto-key-retrieve \
    --status-fd 1 --verify "$signature" "$package")
  grep -q '^\[GNUPG:\] VALIDSIG ' <<< "$status"
  grep -Eq '^\[GNUPG:\] TRUST_(FULLY|ULTIMATE)( |$)' <<< "$status"
  if grep -Eq '^\[GNUPG:\] (BADSIG|ERRSIG|EXPSIG|EXPKEYSIG|REVKEYSIG|KEYREVOKED|KEYEXPIRED|SIGEXPIRED)( |$)' <<< "$status"; then
    echo "Rejected signature: $file" >&2
    exit 1
  fi
  test "$(pacman -Qp "$package" 2>/dev/null)" = "$name $version"
  printf '%s|%s|%s|%s|%s\n' "$repo" "$name" "$version" "$(sha256sum "$package" | cut -d' ' -f1)" "$(sha256sum "$signature" | cut -d' ' -f1)" >> "$report"
  echo "Verified: $file"
done < bundle-dependencies.txt
test -s "$report"
test "$(wc -l < "$report")" = "$(wc -l < bundle-dependencies.txt)"
mv "$report" verified-packages.txt
sha256sum verified-packages.txt > verified-packages.sha256
