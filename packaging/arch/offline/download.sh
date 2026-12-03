#!/usr/bin/env bash
set -euo pipefail
export LC_ALL=C
snapshot=${1:?snapshot required}
[[ "$snapshot" =~ ^[0-9]{4}/[0-9]{2}/[0-9]{2}$ ]]
cache="/snapshot-cache/${snapshot//\//-}/packages"
mkdir -p "$cache"
cd /output
sha256sum -c SHA256SUMS
command -v curl
rm -f download-report.txt download-report.sha256
: > download-report.txt.tmp

download_file() {
  local dest=$1 primary=$2 alternate=$3 expected_size=$4 url attempt result
  local -a urls=("$primary" "$alternate")
  if [[ -n "${GU_PACKAGE_MIRROR:-}" ]]; then
    [[ "$GU_PACKAGE_MIRROR" =~ ^https://[A-Za-z0-9.-]+(/[A-Za-z0-9._/-]+)?$ ]] || return 1
    urls+=("${GU_PACKAGE_MIRROR%/}/$repo/os/x86_64/${dest##*/}")
  fi
  for url in "${urls[@]}"; do
    # Keep partial bytes only for the exact same source URL.
    if [[ ! -f "$dest.part.source" ]] || [[ "$(cat "$dest.part.source")" != "$url" ]]; then
      rm -f -- "$dest.part" "$dest.part.source"
    fi
    printf "%s\n" "$url" > "$dest.part.source"
    for attempt in 1 2; do
      # A partial file belongs to the same immutable snapshot package.
      # Resume where supported; retry from zero on range rejection.
      if curl --fail --location --proto '=https' --proto-redir '=https' \
          --connect-timeout 20 --speed-limit 1024 --speed-time 30 --max-time 180 \
          --continue-at - --output "$dest.part" "$url"; then
        if [[ -s "$dest.part" ]] && { [[ -z "$expected_size" ]] || [[ "$(stat -c %s "$dest.part")" == "$expected_size" ]]; }; then
          mv -f "$dest.part" "$dest"
          rm -f -- "$dest.part.source"
          return 0
        fi
        echo "Unexpected download size: ${dest##*/}" >&2
        rm -f -- "$dest.part"
      else
        result=$?
        if [[ "$result" == 33 || "$result" == 22 || "$result" == 36 ]]; then
          rm -f -- "$dest.part"
        fi
      fi
      echo "Download attempt $attempt failed: $url" >&2
    done
    # The next source resets partial bytes if its URL differs.
  done
  echo "All archive paths failed: ${dest##*/}" >&2
  return 1
}
total=$(wc -l < bundle-dependencies.txt)
test "$total" -gt 0
# Validate all entries before starting any concurrent workers.
declare -A seen=()
while IFS='|' read -r repo name version url extra; do
  [[ -z "$extra" && "$repo" =~ ^(core|extra|multilib)$ ]]
  [[ "$name" =~ ^[a-z0-9@._+:-]+$ && -n "$version" ]]
  [[ ! -v 'seen[$name]' ]]
  seen[$name]=1
  file=${url##*/}
  [[ "$file" =~ ^[A-Za-z0-9@._+:-]+\.pkg\.tar\.(zst|xz)$ ]]
  [[ "$url" == "https://archive.archlinux.org/repos/$snapshot/$repo/os/x86_64/$file" && "$file" == "$name-"* ]]
  expected=$(awk -F'|' -v r="$repo" -v n="$name" -v v="$version" '$1==r && $2==n && $3==v {print $4}' bundle-sizes.txt)
  [[ "$expected" =~ ^[1-9][0-9]*$ ]]
done < bundle-dependencies.txt
test "${#seen[@]}" = "$total"
jobs=${GU_DOWNLOAD_JOBS:-4}
[[ "$jobs" =~ ^[1-8]$ ]]
reports=$(mktemp -d /output/.downloads.XXXXXXXX)
trap 'rm -rf -- "$reports"' EXIT
fetch_entry() {
  local repo name version url file expected alternate suffix dest size source
  IFS='|' read -r repo name version url <<< "$1"
  file=${url##*/}
  expected=$(awk -F'|' -v r="$repo" -v n="$name" -v v="$version" '$1==r && $2==n && $3==v {print $4}' bundle-sizes.txt)
  alternate="https://archive.archlinux.org/packages/${name:0:1}/$name/$file"
  for suffix in '' .sig; do
    dest="$cache/$file$suffix"
    for source in "$dest" "$dest.part" "$dest.part.source"; do
      test ! -L "$source" || return 1
    done
    size=""
    if [[ -z "$suffix" ]]; then size="$expected"; fi
    if [[ -f "$dest" && -s "$dest" ]] && { [[ -z "$size" ]] || [[ "$(stat -c %s "$dest")" == "$size" ]]; }; then
      echo "Cached: $file$suffix"
      continue
    fi
    source="/host-pkg-cache/$file$suffix"
    if [[ -f "$source" && ! -L "$source" && -s "$source" ]] && { [[ -z "$size" ]] || [[ "$(stat -c %s "$source")" == "$size" ]]; }; then
      cp -- "$source" "$dest.part" || return 1
      mv -f -- "$dest.part" "$dest" || return 1
      rm -f -- "$dest.part.source"
      echo "Copied from host cache: $file$suffix"
    else
      echo "Downloading: $file$suffix"
      download_file "$dest" "$url$suffix" "$alternate$suffix" "$size" || return 1
    fi
  done
  local hash
  hash=$(sha256sum "$cache/$file") || return 1
  printf '%s|%s|%s\n' "$name" "$version" "${hash%% *}" > "$reports/$name.tmp" || return 1
  mv "$reports/$name.tmp" "$reports/$name"
}
for pass in 1 2; do
  echo "Download pass $pass"
  running=0
  while IFS= read -r entry; do
    IFS='|' read -r repo name version url <<< "$entry"
    [[ ! -f "$reports/$name" ]] || continue
    (fetch_entry "$entry" || { echo "Deferred: $name" >&2; exit 1; }) &
    running=$((running+1))
    if (( running >= jobs )); then
      wait || true
      running=0
    fi
  done < bundle-dependencies.txt
  wait || true
  : > download-report.txt.tmp
  : > missing-packages.txt
  while IFS='|' read -r repo name version url; do
    if [[ -f "$reports/$name" ]]; then
      cat "$reports/$name" >> download-report.txt.tmp
    else
      printf '%s|%s|%s|%s\n' "$repo" "$name" "$version" "$url" >> missing-packages.txt
    fi
  done < bundle-dependencies.txt
  count=$(wc -l < download-report.txt.tmp)
  echo "Progress: $count/$total ($((count*100/total))%)"
  [[ -s missing-packages.txt ]] || break
done
test ! -s missing-packages.txt || { cat missing-packages.txt >&2; exit 1; }
test "$(wc -l < download-report.txt.tmp)" = "$total"
mv download-report.txt.tmp download-report.txt
sha256sum download-report.txt > download-report.sha256
echo "Downloaded or cached $total packages; signature trust verification pending"
du -sh "$cache"
