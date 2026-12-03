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
sha256sum -c verified-packages.sha256
test "$(cat snapshot.txt)" = "$snapshot"
test -z "$(ls -A /repository)"
rm -f repository-report.txt repository-report.sha256
work=$(mktemp -d /tmp/gu-repository.XXXXXXXX)
trap 'rm -rf -- "$work"' EXIT
declare -A seen=()
packages=()
: > "$work/expected"
: > "$work/payload-sha256"
hash_file() {
  local value
  value=$(sha256sum "$1")
  printf '%s\n' "${value%% *}"
}
while IFS='|' read -r repo name version url extra; do
  [[ -z "$extra" && "$repo" =~ ^(core|extra|multilib)$ ]]
  [[ "$name" =~ ^[a-z0-9@._+:-]+$ && -n "$version" ]]
  [[ ! -v 'seen[$name]' ]]
  seen[$name]=1
  file=${url##*/}
  [[ "$file" =~ ^[A-Za-z0-9@._+:-]+\.pkg\.tar\.(zst|xz)$ ]]
  [[ "$url" == "https://archive.archlinux.org/repos/$snapshot/$repo/os/x86_64/$file" && "$file" == "$name-"* ]]
  hashes=$(awk -F'|' -v r="$repo" -v n="$name" -v v="$version" '$1==r && $2==n && $3==v && NF==5 {print $4 "|" $5}' verified-packages.txt)
  [[ "$hashes" =~ ^[a-f0-9]{64}\|[a-f0-9]{64}$ ]]
  IFS='|' read -r package_hash signature_hash <<< "$hashes"
  for suffix in '' .sig; do
    source="$cache/$file$suffix"
    test -f "$source" && test ! -L "$source" && test -s "$source"
    cp -- "$source" "/repository/$file$suffix"
  done
  test "$(hash_file "/repository/$file")" = "$package_hash"
  test "$(hash_file "/repository/$file.sig")" = "$signature_hash"
  printf '%s  %s\n' "$package_hash" "$file" "$signature_hash" "$file.sig" >> "$work/payload-sha256"
  packages+=("/repository/$file")
  printf '%s %s\n' "$name" "$version" >> "$work/expected"
done < bundle-dependencies.txt
test "${#packages[@]}" -gt 0
test "${#packages[@]}" = "$(wc -l < verified-packages.txt)"
grep -q '^umu-launcher ' "$work/expected"
repo-add --include-sigs /repository/gameunfold-offline.db.tar.gz "${packages[@]}"
test -s /repository/gameunfold-offline.db.tar.gz
test -s /repository/gameunfold-offline.files.tar.gz
# Inspect the generated database through pacman without touching system state.
mkdir -p "$work/db/local" "$work/root" "$work/cache"
cat > "$work/pacman.conf" <<EOF
[options]
Architecture = x86_64
SigLevel = Required DatabaseOptional TrustedOnly
LocalFileSigLevel = Required TrustedOnly
GPGDir = /etc/pacman.d/gnupg
[gameunfold-offline]
Server = file:///repository
EOF
p=(pacman --config "$work/pacman.conf" --root "$work/root" --dbpath "$work/db" --cachedir "$work/cache" --logfile "$work/pacman.log")
"${p[@]}" -Sy --noconfirm
"${p[@]}" -Sl gameunfold-offline | awk '{print $2, $3}' | sort > "$work/actual"
sort "$work/expected" > "$work/expected.sorted"
# The minimal Arch image does not ship diffutils.
# Both inventories are sorted, nonempty and normalized to one record per line.
if [[ "$(cat "$work/expected.sorted")" != "$(cat "$work/actual")" ]]; then
  echo "Repository inventory differs from verified dependency plan" >&2
  echo "Expected:" >&2
  cat "$work/expected.sorted" >&2
  echo "Actual:" >&2
  cat "$work/actual" >&2
  exit 1
fi
# Ensure every repository entry carries an embedded upstream signature.
mkdir "$work/extracted"
bsdtar -xf /repository/gameunfold-offline.db.tar.gz -C "$work/extracted"
count=0
while IFS= read -r -d '' desc; do
  awk '$0=="%PGPSIG%" {getline; if(length($0)>0) found=1} END {exit !found}' "$desc"
  count=$((count+1))
done < <(find "$work/extracted" -type f -name desc -print0)
test "$count" = "${#packages[@]}"
(
  cd /repository
  cp "$work/payload-sha256" SHA256SUMS
  sha256sum gameunfold-offline.db.tar.gz gameunfold-offline.files.tar.gz >> SHA256SUMS
  sha256sum -c SHA256SUMS > /output/repository-checksums.log
)
{
  printf 'Snapshot: %s\nPackages: %s\nEmbedded signatures: %s\n' "$snapshot" "${#packages[@]}" "$count"
  echo 'Local pacman database matches verified dependency plan.'
  echo 'Database unsigned; upstream package signatures required.'
  echo 'No installation performed.'
} > repository-report.txt
cp /repository/SHA256SUMS repository-payload.sha256
sha256sum repository-report.txt repository-payload.sha256 repository-checksums.log > repository-report.sha256
cat repository-report.txt
