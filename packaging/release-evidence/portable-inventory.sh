#!/usr/bin/env bash
set -euo pipefail
target=$1
work=$(realpath "$2")
source=$(realpath "$3")
revision=$(git -C "$source" rev-parse HEAD)
mkdir -p "$work/reports"
git -C "$source" archive "$revision" > "$work/source.tar"
printf '%s\n' "$revision" > "$work/reports/source-revision.txt"
cp "$source/packaging/release-evidence/"{portable-provenance,package-provenance}.py "$work/"
if [[ "$target" == appimage ]]; then
    test "$(podman info --format '{{.Host.Security.Rootless}}')" = true
    image=dockerhub.timeweb.cloud/library/ubuntu:24.04
    podman image exists "$image"
    podman image inspect --format '{{.Id}} {{.Digest}} {{.RepoDigests}}' "$image" > "$work/reports/image.txt"
    cache="$HOME/.cache/gameunfold-ci/ubuntu-24.04"
    mkdir -p "$cache/"{apt,portable-pip,portable-wheels,appimage-tools}
    exec 9>"$cache/lock"
    flock -w 900 9
    fixture="gu-portable-inventory-$GITHUB_RUN_ID-$GITHUB_RUN_ATTEMPT"
    fixture_image="localhost/$fixture:ci"
    trap 'podman rm -f "$fixture" >/dev/null 2>&1 || true; podman image rm "$fixture_image" >/dev/null 2>&1 || true' EXIT
    mounts=(-v "$work:/work:rw" -v "$source/packaging/appimage:/portable:ro")
    podman run --name "$fixture" --pull=never --security-opt=no-new-privileges \
        -e PIP_CACHE_DIR=/pip-cache \
        -v "$cache/apt:/var/cache/apt/archives:rw" \
        -v "$cache/portable-pip:/pip-cache:rw" -v "$cache/portable-wheels:/wheel-cache:rw" \
        -v "$cache/appimage-tools:/appimage-tools:rw" \
        "${mounts[@]}" "$image" bash -ec '
        bash /portable/probe.sh
        bash /portable/build-appdir.sh
        apt-get install -y --no-install-recommends curl ca-certificates file squashfs-tools desktop-file-utils
        bash /portable/prepare-tools.sh
        dpkg-query -W > /work/reports/build-container-packages.txt
    '
    podman commit "$fixture" "$fixture_image"
    podman rm "$fixture"
    podman run --rm --pull=never --network=none --security-opt=no-new-privileges \
        -v "$cache/appimage-tools:/appimage-tools:ro" "${mounts[@]}" \
        "$fixture_image" bash -ec '
        set -o pipefail
        bash /portable/build-image.sh
        package="/work/image/GameUnfold-development-${1:0:12}-x86_64.AppImage"
        (cd /work/image; sha256sum -c SHA256SUMS)
        # The runner-owned /work mount is deliberately private (0700).
        # Stage an identical executable in the disposable container, rather
        # than relaxing the permissions of any host directory.
        extract=$(mktemp -d)
        local_package="$extract/$(basename "$package")"
        install -m755 "$package" "$local_package"
        cmp "$package" "$local_package"
        chown nobody "$extract"
        cd "$extract"
        runuser -u nobody -- "$local_package" --appimage-extract >/dev/null
        cmp "$package" "$local_package"
        args=(appimage "$package" /work/source.tar "$extract/squashfs-root" /work/reports "$1")
        python3 /work/portable-provenance.py "${args[@]}"
        python3 /work/portable-provenance.py "${args[@]}" --verify
        cp /work/reports/portable-python.cdx.json /tmp/gu-original.json
        printf "\n" >> /work/reports/portable-python.cdx.json
        if python3 /work/portable-provenance.py "${args[@]}" --verify; then exit 1; fi
        mv /tmp/gu-original.json /work/reports/portable-python.cdx.json
        python3 /work/portable-provenance.py "${args[@]}" --verify
    ' bash "$revision"
elif [[ "$target" == flatpak ]]; then
    cache="$HOME/.cache/gameunfold-ci/flatpak-25.08"
    mkdir -p "$cache"
    exec 9>"$cache/lock"
    flock -w 900 9
    export FLATPAK_USER_DIR="$cache/installation"
    export XDG_DATA_HOME="$work/data" XDG_CONFIG_HOME="$work/config"
    export XDG_CACHE_HOME="$cache/cache" XDG_STATE_HOME="$work/state"
    mkdir -p "$XDG_DATA_HOME" "$XDG_CONFIG_HOME" "$XDG_STATE_HOME" "$work/manifest/source"
    for ref in org.freedesktop.Platform org.freedesktop.Sdk org.freedesktop.Platform.Compat.i386 \
        org.freedesktop.Platform.GL.default org.freedesktop.Platform.GL32.default \
        org.freedesktop.Platform.VulkanLayer.MangoHud; do
        commit=$(flatpak --user info --arch=x86_64 --show-commit "$ref//25.08")
        [[ "$commit" =~ ^[0-9a-f]{64}$ ]]
        printf '%s %s\n' "$ref/x86_64/25.08" "$commit"
    done > "$work/reports/external-runtime-commits.txt"
    tar -xf "$work/source.tar" -C "$work/manifest/source"
    cp "$source/packaging/flatpak/io.github.JstexKU.GameUnfold.json" "$work/manifest/"
    lock="$source/packaging/flatpak/wheels-lock.json"
    if [[ ! -f "$lock" ]]; then
        lock="$work/wheels-input-lock.json"
        python3 "$source/packaging/flatpak/prepare-build-lock.py" "$cache/pypi-metadata" "$lock"
    fi
    python3 "$source/packaging/flatpak/prepare-wheels.py" "$work/manifest/python-wheels.json" \
        "$cache/pypi-metadata" "$lock" "$work/reports/wheels-lock.json"
    cp "$work/manifest/"{python-wheels.json,io.github.JstexKU.GameUnfold.json} "$work/reports/"
    flatpak-builder --user --arch=x86_64 --state-dir="$cache/builder" --download-only \
        "$work/build" "$work/manifest/io.github.JstexKU.GameUnfold.json"
    flatpak-builder --user --arch=x86_64 --state-dir="$cache/builder" --disable-download \
        --force-clean --repo="$work/repo" "$work/build" "$work/manifest/io.github.JstexKU.GameUnfold.json"
    app=io.github.JstexKU.GameUnfold
    ref="app/$app/x86_64/master"
    commit=$(ostree --repo="$work/repo" rev-parse "$ref")
    [[ "$commit" =~ ^[0-9a-f]{64}$ ]]
    package="$work/GameUnfold-development-${revision:0:12}-x86_64.flatpak"
    flatpak build-bundle --arch=x86_64 "$work/repo" "$package" "$app" master
    ostree --repo="$work/imported" init --mode=archive
    flatpak build-import-bundle "$work/imported" "$package"
    test "$(ostree --repo="$work/imported" rev-parse "$ref")" = "$commit"
    ostree --repo="$work/imported" checkout --user-mode "$commit" "$work/checkout"
    test -f "$work/checkout/metadata"
    cp "$work/checkout/metadata" "$work/reports/flatpak-metadata.txt"
    printf '%s\n' "$commit" > "$work/reports/ostree-commit.txt"
    args=(flatpak "$package" "$work/source.tar" "$work/checkout/files" "$work/reports" "$revision" --commit "$commit")
    python3 "$work/portable-provenance.py" "${args[@]}"
    python3 "$work/portable-provenance.py" "${args[@]}" --verify
    cp "$work/reports/portable-python.cdx.json" "$work/original.json"
    printf '\n' >> "$work/reports/portable-python.cdx.json"
    if python3 "$work/portable-provenance.py" "${args[@]}" --verify; then exit 1; fi
    mv "$work/original.json" "$work/reports/portable-python.cdx.json"
    python3 "$work/portable-provenance.py" "${args[@]}" --verify
else
    exit 2
fi
(cd "$work/reports"; sha256sum -- * > "$work/SHA256SUMS"; mv "$work/SHA256SUMS" .; sha256sum -c SHA256SUMS)
