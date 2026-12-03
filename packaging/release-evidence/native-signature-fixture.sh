#!/usr/bin/env bash
# Actual package-format fixtures, in a disposable rootless container only.
set -euo pipefail
export LC_ALL=C
target=$1
test "$(id -u)" = 0
test "$(ls /sys/class/net)" = lo
. /etc/os-release
case "$target:$ID:$VERSION_ID" in
    deb:ubuntu:24.04|rpm:fedora:44) ;;
    *) exit 2 ;;
esac
work=$(mktemp -d /tmp/gu-native-sign.XXXXXXXX)
chmod 755 "$work"
cleanup() {
    for keyhome in "$work/owner" "$work/foreign"; do
        if [[ -d "$keyhome" ]]; then
            gpgconf --homedir "$keyhome" --kill all || true
        fi
    done
    rm -rf -- "$work"
}
trap cleanup EXIT
make_key() {
    local home=$1 label=$2
    mkdir -m700 "$home"
    gpg --homedir "$home" --batch --pinentry-mode loopback --passphrase '' \
        --quick-generate-key "GameUnfold disposable native CI $label" rsa2048 sign 1d
    gpg --homedir "$home" --batch --with-colons --list-secret-keys \
        | awk -F: '$1=="fpr" && !seen++ {print $10}'
}
owner=$(make_key "$work/owner" owner)
foreign=$(make_key "$work/foreign" foreign)
[[ "$owner" =~ ^[A-F0-9]{40}$ && "$foreign" =~ ^[A-F0-9]{40}$ && "$owner" != "$foreign" ]]
gpg --homedir "$work/owner" --batch --export "$owner" > "$work/owner.gpg"
gpg --homedir "$work/owner" --batch --armor --export "$owner" > "$work/owner.asc"
chmod 644 "$work/owner."{gpg,asc}
reject() {
    local label=$1 pattern=$2
    shift 2
    if "$@" > "$work/rejected.txt" 2>&1; then
        cat "$work/rejected.txt"
        echo "Unexpected acceptance: $label" >&2
        exit 1
    fi
    cat "$work/rejected.txt"
    grep -Eiq "$pattern" "$work/rejected.txt"
    echo "PASS: $label refused"
}
if [[ "$target" = deb ]]; then
    apt-get --version | sed -n '1p'
    mkdir -p "$work/tree/DEBIAN" "$work/tree/usr/share/gu-signature-fixture" "$work/repo"
    cat > "$work/tree/DEBIAN/control" <<'EOF'
Package: gu-signature-fixture
Version: 1.0-1
Architecture: all
Maintainer: Disposable CI fixture
Description: Temporary signing test; not GameUnfold release
EOF
    printf 'CI only\n' > "$work/tree/usr/share/gu-signature-fixture/marker"
    package=gu-signature-fixture_1.0-1_all.deb
    dpkg-deb --root-owner-group --build "$work/tree" "$work/repo/$package"
    cd "$work/repo"
    apt-ftparchive packages . > "$work/Packages"
    mv "$work/Packages" Packages
    apt-ftparchive release . > "$work/Release"
    mv "$work/Release" Release
    cp Release "$work/good-release"
    cp Packages "$work/good-packages"
    cp "$package" "$work/good-package"
    sign_release() {
        local home=$1 fp=$2
        rm -f InRelease Release.gpg
        gpg --homedir "$home" --batch --local-user "$fp" --digest-algo SHA256 \
            --output InRelease --clearsign Release
    }
    sign_release "$work/owner" "$owner"
    cp InRelease "$work/good-inrelease"
    printf 'deb [signed-by=%s] file:%s ./\n' "$work/owner.gpg" "$work/repo" > "$work/sources.list"
    mkdir "$work/empty-sources" "$work/empty-trust"
    apt_local() {
        apt-get -o "Dir::Etc::sourcelist=$work/sources.list" \
            -o "Dir::Etc::sourceparts=$work/empty-sources" \
            -o "Dir::Etc::trustedparts=$work/empty-trust" \
            -o "Dir::State::lists=$work/lists" \
            -o "Acquire::AllowInsecureRepositories=false" \
            -o "Acquire::AllowDowngradeToInsecureRepositories=false" \
            -o "APT::Get::AllowUnauthenticated=false" \
            -o "APT::Update::Error-Mode=any" "$@"
    }
    fresh_update() {
        rm -rf -- "$work/lists"
        mkdir -p "$work/lists/partial"
        apt_local update
    }
    fresh_update
    mkdir "$work/download"
    chmod 777 "$work/download"
    (cd "$work/download"; apt_local download gu-signature-fixture=1.0-1)
    cmp "$work/good-package" "$work/download/$package"
    echo "PASS: APT signed repository and authenticated DEB download"
    # Use the same authenticated index and remove the previous download.
    rm -f "$work/download/$package"
    python3 - "$package" <<'PY'
from pathlib import Path
import sys
path = Path(sys.argv[1])
data = bytearray(path.read_bytes())
data[-1] ^= 1
path.write_bytes(data)
PY
    (cd "$work/download"; reject "APT modified DEB" 'Hash Sum mismatch|Hash mismatch' apt_local download gu-signature-fixture=1.0-1)
    cp "$work/good-package" "$package"
    printf '\n' >> Packages
    reject "APT modified Packages index" 'Hash Sum mismatch|File has unexpected size|Hash mismatch' fresh_update
    cp "$work/good-packages" Packages
    sign_release "$work/foreign" "$foreign"
    reject "APT foreign repository signer" 'NO_PUBKEY|public key is not available|signature.*couldn.t be verified' fresh_update
    rm -f InRelease Release.gpg
    reject "APT unsigned repository" 'not signed|no Release file' fresh_update
    cp "$work/good-inrelease" InRelease
    fresh_update
    echo "PASS: APT restored trusted repository"
else
    rpm --version
    mkdir -p "$work/rpmbuild/"{BUILD,BUILDROOT,RPMS,SOURCES,SPECS,SRPMS}
    cat > "$work/rpmbuild/SPECS/fixture.spec" <<'EOF'
Name: gu-signature-fixture
Version: 1.0
Release: 1
Summary: Disposable CI signature fixture
License: MIT
BuildArch: noarch
%description
Temporary synthetic payload, not GameUnfold release.
%install
mkdir -p %{buildroot}/usr/share/gu-signature-fixture
printf 'CI only\n' > %{buildroot}/usr/share/gu-signature-fixture/marker
%files
/usr/share/gu-signature-fixture/marker
EOF
    rpmbuild -bb --define "_topdir $work/rpmbuild" "$work/rpmbuild/SPECS/fixture.spec"
    packages=("$work/rpmbuild/RPMS/noarch/"*.rpm)
    test "${#packages[@]}" = 1
    cp "${packages[0]}" "$work/unsigned.rpm"
    cp "$work/unsigned.rpm" "$work/trusted.rpm"
    cp "$work/unsigned.rpm" "$work/foreign.rpm"
    sign_rpm() {
        local home=$1 fp=$2 package=$3
        GNUPGHOME="$home" rpmsign --define "_openpgp_sign gpg" \
            --define "_openpgp_sign_id $fp" --define "_gpg_path $home" --addsign "$package"
    }
    sign_rpm "$work/owner" "$owner" "$work/trusted.rpm"
    sign_rpm "$work/foreign" "$foreign" "$work/foreign.rpm"
    mkdir "$work/rpmdb" "$work/keyring"
    # Explicit isolated RPM database AND keyring, no host/system key import.
    opts=(--dbpath "$work/rpmdb" --define "_keyring rpmdb" \
          --define "_keyringpath $work/keyring" --define "_pkgverify_level all")
    rpm "${opts[@]}" --initdb
    rpmkeys "${opts[@]}" --import "$work/owner.asc"
    verify_rpm() {
        rpmkeys "${opts[@]}" --checksig "$1"
    }
    verify_rpm "$work/trusted.rpm" | tee "$work/positive.txt"
    grep -Ei 'signatures.* OK$' "$work/positive.txt"
    echo "PASS: native RPM signature and digests verified"
    reject "RPM foreign signing key" 'NOT OK|NOKEY|SIGNATURES' verify_rpm "$work/foreign.rpm"
    reject "RPM unsigned package" 'NOT OK|SIGNATURES' verify_rpm "$work/unsigned.rpm"
    cp "$work/trusted.rpm" "$work/tampered.rpm"
    python3 - "$work/tampered.rpm" <<'PY'
from pathlib import Path
import sys
path = Path(sys.argv[1])
data = bytearray(path.read_bytes())
data[-1] ^= 1
path.write_bytes(data)
PY
    reject "RPM changed payload" 'NOT OK|DIGESTS|BAD' verify_rpm "$work/tampered.rpm"
    verify_rpm "$work/trusted.rpm"
    echo "PASS: RPM original remains valid"
fi
echo "PASS: $target native signature fixture"
