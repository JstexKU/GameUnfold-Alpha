#!/usr/bin/env bash
# Pin the known-good CI fixture; never rely on a live GitHub releases query.
set -euo pipefail
cache=$1
destination=$2
name=GE-Proton11-14-x86_64
archive="$cache/$name.tar.gz"
digest=26bcea3324b68dee68bf6b9b005f4425cdb9c29872e126d790df5abfebe332a8
size=598620532
mkdir -p "$cache" "$destination"
verify() {
    [[ -f "$1" && ! -L "$1" ]] &&
        [[ "$(stat -c %s "$1")" = "$size" ]] &&
        printf '%s  %s\n' "$digest" "$1" | sha256sum -c -
}
if ! verify "$archive"; then
    rm -f -- "$archive" "$archive.part"
    curl --fail --location --proto '=https' --proto-redir '=https' \
        --retry 4 --retry-all-errors --retry-max-time 900 \
        --connect-timeout 20 --speed-limit 1024 --speed-time 60 --max-time 900 \
        --output "$archive.part" \
        "https://github.com/GloriousEggroll/proton-ge-custom/releases/download/GE-Proton11-14/$name.tar.gz"
    verify "$archive.part"
    mv -- "$archive.part" "$archive"
else
    echo "Reusing verified GE-Proton archive"
fi
# The job-local destination is empty; no user-managed installations are touched.
test ! -e "$destination/$name"
tar --extract --gzip --file "$archive" --directory "$destination" --no-same-owner --no-same-permissions
test -x "$destination/$name/proton"
test -f "$destination/$name/toolmanifest.vdf"
test -f "$destination/$name/files/bin/wine"
printf 'Pinned CI Proton: %s SHA256=%s\n' "$name" "$digest"
