#!/usr/bin/env bash
# Minimal actual portable-format fixtures; never install or publish them.
set -euo pipefail
export LC_ALL=C
target=$1
revision=$2
verifier=$(realpath "$3")
[[ "$revision" =~ ^[a-f0-9]{40}$ ]]
work=$(mktemp -d /tmp/gu-portable-signature.XXXXXXXX)
cleanup() {
    for home in "$work/owner" "$work/foreign"; do
        if [[ -d "$home" ]]; then
            gpgconf --homedir "$home" --kill all || true
        fi
    done
    rm -rf -- "$work"
}
trap cleanup EXIT
make_key() {
    local home=$1 label=$2
    mkdir -m700 "$home"
    gpg --homedir "$home" --batch --pinentry-mode loopback --passphrase '' \
        --quick-generate-key "GameUnfold disposable portable CI $label" rsa2048 sign 1d
    gpg --homedir "$home" --batch --with-colons --list-secret-keys \
        | awk -F: '$1=="fpr" && !seen++ {print $10}'
}
owner=$(make_key "$work/owner" owner)
foreign=$(make_key "$work/foreign" foreign)
[[ "$owner" =~ ^[A-F0-9]{40}$ && "$foreign" =~ ^[A-F0-9]{40}$ && "$owner" != "$foreign" ]]
gpg --homedir "$work/owner" --batch --export "$owner" > "$work/owner.gpg"
gpg --homedir "$work/foreign" --batch --export "$foreign" > "$work/foreign.gpg"
cat "$work/owner.gpg" "$work/foreign.gpg" > "$work/both.gpg"
reject() {
    local label=$1 pattern=$2
    shift 2
    if "$@" > "$work/rejection.log" 2>&1; then
        cat "$work/rejection.log"
        echo "Unexpected acceptance: $label" >&2
        exit 1
    fi
    cat "$work/rejection.log"
    grep -Eiq "$pattern" "$work/rejection.log"
    echo "PASS: $label refused"
}
mkdir "$work/staging"
if [[ "$target" = appimage ]]; then
    test "$(ls /sys/class/net)" = lo
    tools=/appimage-tools
    printf '%s  %s\n' \
        ed4ce84f0d9caff66f50bcca6ff6f35aae54ce8135408b3fa33abfc3cb384eb0 "$tools/appimagetool-1.9.1" \
        2fca8b443c92510f1483a883f60061ad09b46b978b2631c807cd873a47ec260d "$tools/runtime-20251108" | sha256sum -c
    mkdir "$work/tool" "$work/Fixture.AppDir"
    app="$work/Fixture.AppDir"
    cat > "$app/AppRun" <<'EOF'
#!/bin/sh
printf 'GU_PORTABLE_SIGNATURE_FIXTURE\n'
EOF
    chmod 755 "$app/AppRun"
    cat > "$app/gu-fixture.desktop" <<'EOF'
[Desktop Entry]
Type=Application
Name=GameUnfold disposable signature fixture
Exec=AppRun
Icon=gu-fixture
Categories=Game;
Terminal=false
EOF
    cat > "$app/gu-fixture.svg" <<'EOF'
<svg xmlns="http://www.w3.org/2000/svg" width="64" height="64"><rect width="64" height="64" fill="#246"/></svg>
EOF
    ln -s gu-fixture.svg "$app/.DirIcon"
    (cd "$work/tool"; cp "$tools/appimagetool-1.9.1" ./appimagetool; chmod 755 ./appimagetool
     ./appimagetool --appimage-extract >/dev/null)
    package="$work/staging/fixture.AppImage"
    ARCH=x86_64 VERSION=ci-test "$work/tool/squashfs-root/AppRun" \
        --runtime-file "$tools/runtime-20251108" "$app" "$package"
    chmod 755 "$package"
    mkdir "$work/extracted"
    (cd "$work/extracted"; "$package" --appimage-extract >/dev/null
     test "$(./squashfs-root/AppRun)" = GU_PORTABLE_SIGNATURE_FIXTURE)
    echo "PASS: actual Type 2 AppImage fixture extracted"
elif [[ "$target" = flatpak ]]; then
    test "$(id -u)" -ne 0
    # No installation or remote modification outside these disposable repos.
    export XDG_DATA_HOME="$work/data" XDG_CONFIG_HOME="$work/config"
    export XDG_CACHE_HOME="$work/cache" XDG_STATE_HOME="$work/state"
    mkdir -p "$XDG_DATA_HOME" "$XDG_CONFIG_HOME" "$XDG_CACHE_HOME" "$XDG_STATE_HOME"
    app=io.github.JstexKU.GameUnfold.SignatureFixture
    ref="app/$app/x86_64/master"
    make_repo() {
        local label=$1 commit_signer=$2 summary_signer=$3
        local repo="$work/$label" build="$work/build-$label"
        mkdir -p "$build/files/bin" "$build/export"
        cat > "$build/metadata" <<EOF
[Application]
name=$app
runtime=org.freedesktop.Platform/x86_64/25.08
sdk=org.freedesktop.Sdk/x86_64/25.08
command=fixture
EOF
        printf '#!/bin/sh\nprintf "fixture %s\\n"\n' "$label" > "$build/files/bin/fixture"
        chmod 755 "$build/files/bin/fixture"
        args=(--arch=x86_64 --no-update-summary)
        if [[ "$commit_signer" != none ]]; then
            local fp=$owner
            if [[ "$commit_signer" = foreign ]]; then fp=$foreign; fi
            args+=(--gpg-sign="$fp" --gpg-homedir="$work/$commit_signer")
        fi
        flatpak build-export "${args[@]}" "$repo" "$build" master
        args=(-u)
        if [[ "$summary_signer" != none ]]; then
            local fp=$owner
            if [[ "$summary_signer" = foreign ]]; then fp=$foreign; fi
            args+=(--gpg-sign="$fp" --gpg-homedir="$work/$summary_signer")
        fi
        ostree --repo="$repo" summary "${args[@]}"
    }
    pull_repo() {
        local label=$1 client="$work/client-$1"
        mkdir "$client" || return
        ostree --repo="$client" init --mode=archive || return
        ostree --repo="$client" remote add --gpg-import="$work/owner.gpg" \
            --set=gpg-verify=true --set=gpg-verify-summary=true fixture "file://$work/$label" || return
        ostree --repo="$client" remote summary fixture || return
        ostree --repo="$client" pull --disable-static-deltas fixture "$ref"
    }
    make_repo good owner owner
    pull_repo good
    commit=$(ostree --repo="$work/good" rev-parse "$ref")
    test "$(ostree --repo="$work/client-good" rev-parse "fixture:$ref")" = "$commit"
    ostree --repo="$work/client-good" checkout --user-mode "$commit" "$work/checkout"
    test "$("$work/checkout/files/bin/fixture")" = "fixture good"
    echo "PASS: trusted OSTree summary and commit, exact checkout"
    make_repo bad-summary owner foreign
    reject "foreign OSTree summary" 'GPG|signature|public key|trusted key' pull_repo bad-summary
    make_repo unsigned-summary owner none
    reject "unsigned OSTree summary" 'GPG|signature|summary.sig' pull_repo unsigned-summary
    make_repo bad-commit foreign owner
    reject "foreign OSTree commit" 'GPG|signature|public key|trusted key' pull_repo bad-commit
    make_repo unsigned-commit none owner
    reject "unsigned OSTree commit" 'GPG|signature' pull_repo unsigned-commit
    package="$work/staging/fixture.flatpak"
    flatpak build-bundle --arch=x86_64 "$work/good" "$package" "$app" master
    ostree --repo="$work/import" init --mode=archive
    flatpak build-import-bundle "$work/import" "$package"
    test "$(ostree --repo="$work/import" rev-parse "$ref")" = "$commit"
    echo "PASS: actual Flatpak bundle exported and reimported"
else
    exit 2
fi
# Authenticate the exact binary, not just a filename or a commit identity.
python3 - "$package" "$revision" <<'PY'
import hashlib
import json
import sys
from pathlib import Path

package = Path(sys.argv[1])
with package.open("rb") as handle:
    digest = hashlib.file_digest(handle, "sha256").hexdigest()
manifest = {
    "schema": 1, "project": "GameUnfold", "version": "0.0.30",
    "source_revision": sys.argv[2], "channel": "ci-test",
    "files": [{"name": package.name, "size": package.stat().st_size, "sha256": digest}],
}
(package.parent / "release-manifest.json").write_text(json.dumps(manifest) + "\n")
PY
stage="$work/staging"
manifest="$stage/release-manifest.json"
sig="$manifest.sig"
sign_manifest() {
    rm -f "$sig"
    gpg --homedir "$1" --batch --local-user "$2" --digest-algo SHA256 \
        --output "$sig" --detach-sign "$manifest"
}
verify_manifest() {
    python3 "$verifier" "$stage" --keyring "$work/both.gpg" --fingerprint "$owner" \
        --revision "$revision" --version 0.0.30 --channel ci-test
}
sign_manifest "$work/owner" "$owner"
verify_manifest
echo "PASS: actual $target binary authenticated by pinned manifest"
cp "$package" "$work/original"
python3 - "$package" <<'PY'
import sys
from pathlib import Path
path = Path(sys.argv[1])
with path.open("r+b") as handle:
    handle.seek(-1, 2)
    byte = handle.read(1)
    handle.seek(-1, 2)
    handle.write(bytes([byte[0] ^ 1]))
PY
reject "$target altered binary" 'Digest mismatch' verify_manifest
cp "$work/original" "$package"
sign_manifest "$work/foreign" "$foreign"
reject "$target foreign manifest signer" 'Signer does not match' verify_manifest
rm "$sig"
reject "$target missing manifest signature" 'release-manifest.json.sig' verify_manifest
sign_manifest "$work/owner" "$owner"
verify_manifest
echo "PASS: $target portable signature fixture"
