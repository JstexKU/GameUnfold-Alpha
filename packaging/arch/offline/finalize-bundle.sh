#!/usr/bin/env bash
# Assemble and round-trip a development bundle; no release signing.
set -euo pipefail
export LC_ALL=C
work=$(cd -- "${1:?job directory required}" && pwd)
scripts=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
snapshot=$(cat "$work/snapshot.txt")
[[ "$snapshot" =~ ^[0-9]{4}/[0-9]{2}/[0-9]{2}$ ]]
revision=$(cat "$work/application/source-revision.txt")
[[ "$revision" =~ ^[a-f0-9]{40}$ ]]
(cd "$work/repository"; sha256sum -c SHA256SUMS >/dev/null)
(cd "$work/application"; sha256sum -c SHA256SUMS)
shopt -s nullglob
apps=("$work"/application/gameunfold-*-1-x86_64.pkg.tar.zst)
test "${#apps[@]}" = 1
test ! -e "${apps[0]}.sig"
name="GameUnfold-Arch-Offline-Base-development-${revision:0:12}"
stage=$(mktemp -d "$work/.bundle-stage.XXXXXXXX")
trap 'rm -rf -- "$stage"' EXIT
mkdir "$stage/$name" "$work/archive" "$work/unpacked"
bundle="$stage/$name"
mkdir "$bundle/application" "$bundle/repository" "$bundle/manifest"
# Explicit allowlist; never ship fixture cache, test keys or runner data.
cp -- "$work/application/"{SHA256SUMS,source-revision.txt,python-abi.txt} "${apps[0]}" "$bundle/application/"
while read -r hash file extra; do
  [[ -z "$extra" && "$hash" =~ ^[a-f0-9]{64}$ && "$file" =~ ^[A-Za-z0-9@._+:-]+$ ]]
  test -f "$work/repository/$file" && test ! -L "$work/repository/$file"
  cp -- "$work/repository/$file" "$bundle/repository/$file"
done < "$work/repository/SHA256SUMS"
cp -- "$work/repository/SHA256SUMS" "$bundle/repository/"
# Canonical relative symlinks for pacman, recreated rather than copied.
ln -s gameunfold-offline.db.tar.gz "$bundle/repository/gameunfold-offline.db"
ln -s gameunfold-offline.files.tar.gz "$bundle/repository/gameunfold-offline.files"
cp -- "$work/"{snapshot.txt,bundle-dependencies.txt,bundle-sizes.txt,bundle-total.txt,required-host-providers.txt,host-graphics-packages.txt,verified-packages.txt,repository-report.txt,application-report.txt} "$bundle/manifest/"
cp -- "$scripts/"{install.sh,preflight.sh,INSTALL.md} "$bundle/"
chmod 644 "$bundle/"{install.sh,preflight.sh,INSTALL.md}
(cd "$bundle"; find . -type f -print0 | sort -z | xargs -0 sha256sum > "$stage/SHA256SUMS"; mv "$stage/SHA256SUMS" SHA256SUMS)
archive="$work/archive/$name.tar.zst"
tar --zstd -cf "$archive" -C "$stage" "$name"
(cd "$work/archive"; sha256sum "$name.tar.zst" > SHA256SUMS; sha256sum -c SHA256SUMS)
tar --zstd -xf "$archive" -C "$work/unpacked"
unpacked="$work/unpacked/$name"
(cd "$unpacked"; sha256sum -c SHA256SUMS >/dev/null)
test "$(readlink "$unpacked/repository/gameunfold-offline.db")" = gameunfold-offline.db.tar.gz
test "$(readlink "$unpacked/repository/gameunfold-offline.files")" = gameunfold-offline.files.tar.gz
(cd "$unpacked/repository"; sha256sum -c SHA256SUMS >/dev/null)
(cd "$unpacked/application"; sha256sum -c SHA256SUMS)
bash -n "$unpacked/install.sh"
bash -n "$unpacked/preflight.sh"
printf '%s\n' "$unpacked" > "$work/unpacked-path.txt"
printf 'Development archive: %s\nSnapshot: %s\nRevision: %s\nArchive bytes: %s\nRound-trip checksums: PASS\nApplication unsigned; not for public distribution.\n' "$name.tar.zst" "$snapshot" "$revision" "$(stat -c %s "$archive")" > "$work/archive-report.txt"
cat "$work/archive-report.txt"
