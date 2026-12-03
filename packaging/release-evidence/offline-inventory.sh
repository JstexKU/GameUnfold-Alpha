#!/usr/bin/env bash
# Read only verified snapshot cache inside an isolated Arch container.
set -euo pipefail
export LC_ALL=C
snapshot=$1
[[ "$snapshot" =~ ^[0-9]{4}/[0-9]{2}/[0-9]{2}$ ]]
test "$(id -u)" = 0
. /etc/os-release
test "$ID" = arch
cache="/snapshot-cache/${snapshot//\//-}/packages"
cd /output
sha256sum -c SHA256SUMS
sha256sum -c verified-packages.sha256
mkdir /output/package-metadata
while IFS='|' read -r repo name version url extra; do
    [[ -z "$extra" && "$name" =~ ^[a-z0-9@._+:-]+$ ]]
    file=${url##*/}
    package="$cache/$file"
    test -f "$package" && test ! -L "$package"
    test "$(pacman -Qp "$package" 2>/dev/null)" = "$name $version"
    bsdtar -xOf "$package" .PKGINFO > "/output/package-metadata/$name.info"
    test -s "/output/package-metadata/$name.info"
    bsdtar -tf "$package" | awk '{
        name=$0; sub(/\/$/, "", name); n=split(name, p, "/");
        if (n>1 && (name ~ /^(\.\/)?usr\/share\/licenses\// ||
            tolower(p[n]) ~ /^(license|copying|notice|copyright)([._-]|$)/)) print $0
    }' > "/output/package-metadata/$name.notices"
    echo "Inventory: $repo/$name $version"
done < bundle-dependencies.txt
