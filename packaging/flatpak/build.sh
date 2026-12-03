#!/usr/bin/env bash
# Run as the ordinary CI user; all Flatpak data is confined to the job/cache.
set -euo pipefail
test "$(id -u)" != 0
test "$(uname -m)" = x86_64
for tool in flatpak flatpak-builder bwrap python3 curl makensis xvfb-run Xvfb xauth; do
    command -v "$tool" || { echo "Missing runner prerequisite: $tool" >&2; exit 1; }
done
work=$(realpath "$1")
source=$(realpath "$2")
cache=$(realpath "$3")
export FLATPAK_USER_DIR="$cache/installation"
export XDG_DATA_HOME="$work/data"
export XDG_CONFIG_HOME="$work/config"
export XDG_CACHE_HOME="$cache/cache"
export XDG_STATE_HOME="$work/state"
mkdir -p "$FLATPAK_USER_DIR" "$XDG_DATA_HOME" "$XDG_CONFIG_HOME" "$XDG_CACHE_HOME" "$XDG_STATE_HOME"
flatpak --version
flatpak-builder --version
# Inspect the persistent user installation before contacting Flathub.
# Even remote-add --if-not-exists may fetch the remote descriptor first.
missing=()
for ref in org.freedesktop.Platform org.freedesktop.Sdk org.freedesktop.Platform.Compat.i386; do
    if flatpak --user info --arch=x86_64 "$ref//25.08" >/dev/null 2>&1; then
        echo "Using cached runtime: $ref/x86_64/25.08"
    else
        missing+=("$ref/x86_64/25.08")
    fi
done
# Install signed software/Mesa fallback extensions for deterministic CI.
# Vendor-specific hardware extensions are selected by Flatpak on user systems.
for ref in org.freedesktop.Platform.GL.default org.freedesktop.Platform.GL32.default org.freedesktop.Platform.VulkanLayer.MangoHud; do
    if ! flatpak --user info --arch=x86_64 "$ref//25.08" >/dev/null 2>&1; then
        missing+=("$ref/x86_64/25.08")
    fi
done
if (( ${#missing[@]} )); then
    if ! flatpak --user remotes --columns=name | grep -Fxq flathub; then
        descriptor="$work/flathub.flatpakrepo"
        curl --fail --location --proto '=https' --proto-redir '=https' \
            --connect-timeout 20 --max-time 60 --retry 3 --retry-all-errors \
            --retry-max-time 180 --output "$descriptor" \
            https://flathub.org/repo/flathub.flatpakrepo
        flatpak --user remote-add --if-not-exists flathub "$descriptor"
    fi
    flatpak --user install --noninteractive -y flathub "${missing[@]}"
else
    echo "Platform, SDK and i386 compatibility runtime already installed; skipping Flathub bootstrap and install"
fi
flatpak --user run --unshare=network --command=python3 org.freedesktop.Sdk//25.08 -c 'import sys; assert sys.version_info[:2] == (3,13), sys.version; print(sys.version)'
for ref in org.freedesktop.Platform org.freedesktop.Sdk org.freedesktop.Platform.Compat.i386; do
    echo "$ref/x86_64/25.08"
    flatpak --user info --arch=x86_64 --show-commit "$ref//25.08"
    flatpak --user info --arch=x86_64 --show-location "$ref//25.08"
done
mkdir -p "$work/manifest/source" "$work/reports"
cp "$source/packaging/flatpak/io.github.JstexKU.GameUnfold.json" "$work/manifest/"
git -C "$source" archive HEAD | tar -x -C "$work/manifest/source"
# Use reviewed exact PyPI build-tool file URLs/digests rather than needing
# live metadata for these two releases. Other entries retain verified discovery.
lock="$source/packaging/flatpak/wheels-lock.json"
if [ ! -f "$lock" ]; then
    lock="$work/wheels-input-lock.json"
    python3 "$source/packaging/flatpak/prepare-build-lock.py" "$cache/pypi-metadata" "$lock"
fi
python3 "$source/packaging/flatpak/prepare-wheels.py" "$work/manifest/python-wheels.json" \
    "$cache/pypi-metadata" "$lock" "$work/reports/wheels-lock.json"
cp "$work/manifest/python-wheels.json" "$work/reports/"
flatpak-builder --user --arch=x86_64 --state-dir="$cache/builder" --download-only "$work/build" "$work/manifest/io.github.JstexKU.GameUnfold.json"
flatpak-builder --user --arch=x86_64 --state-dir="$cache/builder" --disable-download --force-clean --repo="$work/repo" "$work/build" "$work/manifest/io.github.JstexKU.GameUnfold.json"
flatpak --user remote-add --no-gpg-verify --if-not-exists gameunfold-ci "$work/repo"
cleanup() {
    local private="$HOME/.var/app/io.github.JstexKU.GameUnfold/data/gameunfold/runtime"
    if [[ -d "$private" && ! -L "$private" && -f "$private/.gu-ci-owner" && ! -L "$private/.gu-ci-owner" ]] &&
        [[ "$(cat "$private/.gu-ci-owner")" = "$work/runtime-integration" ]]; then
        rm -rf -- "$private"
    fi
    flatpak --user uninstall -y io.github.JstexKU.GameUnfold || true
    flatpak --user remote-delete gameunfold-ci || true
}
trap cleanup EXIT
flatpak --user install --noninteractive --no-deps --no-related -y gameunfold-ci io.github.JstexKU.GameUnfold
flatpak --user info --show-permissions io.github.JstexKU.GameUnfold | tee "$work/reports/permissions.txt"
flatpak --user run --unshare=network --nosocket=wayland --nosocket=x11 --nosocket=fallback-x11 --env=QT_QPA_PLATFORM=offscreen --command=python3 io.github.JstexKU.GameUnfold /app/share/gameunfold/smoke.py | tee "$work/reports/smoke.txt"

# Verify default restrictions and explicit per-directory access in real sandbox.
# Fixtures are job-local; no real user files, games or devices are modified.
mkdir -p "$work/selected-games" "$work/private-sibling"
printf selected > "$work/selected-games/marker"
printf private > "$work/private-sibling/marker"
python3 - "$work/reports/permissions.txt" <<'PY'
import configparser
import sys

config = configparser.ConfigParser()
config.read(sys.argv[1])
context = config["Context"]
assert not context.get("filesystems", "").strip(";"), context
assert set(context.get("devices", "").strip(";").split(";")) == {"dri"}, context
assert set(context.get("sockets", "").strip(";").split(";")) == {"wayland", "fallback-x11", "pulseaudio"}, context
assert dict(config.items("Session Bus Policy")) == {"org.freedesktop.portal.background": "talk"}
assert not config.has_section("System Bus Policy") or not config.items("System Bus Policy")
print("PASS: no broad filesystem/device permissions; only Background portal talk")
PY
sandbox_args=(--unshare=network --nosocket=wayland --nosocket=x11 --nosocket=fallback-x11 --nosocket=pulseaudio)
flatpak --user run "${sandbox_args[@]}" --command=python3 io.github.JstexKU.GameUnfold \
    /app/share/gameunfold/sandbox-smoke.py default "$work/selected-games" "$work/private-sibling" \
    | tee "$work/reports/sandbox-default.txt"
flatpak --user run "${sandbox_args[@]}" --filesystem="$work/selected-games:rw" \
    --command=python3 io.github.JstexKU.GameUnfold /app/share/gameunfold/sandbox-smoke.py \
    granted "$work/selected-games" "$work/private-sibling" \
    | tee "$work/reports/sandbox-granted.txt"
test "$(cat "$work/selected-games/result")" = sandbox-write

# Test the upstream UMU CLI and actual i386 execution inside the installed app.
# The installed wrapper is now available on PATH.
flatpak --user run "${sandbox_args[@]}" --command=python3 io.github.JstexKU.GameUnfold \
    /app/share/gameunfold/umu-smoke.py | tee "$work/reports/umu-compatibility.txt"

# Real runtime acceptance: verify upstream and production wrapper.
# Only a dedicated disposable directory is exposed; no persistent override.
# Background portal permission is declared in the manifest.
runtime_work="$work/runtime-integration"
mkdir -p "$runtime_work/game-fixture"
bash "$source/packaging/flatpak/prepare-proton.sh" "$cache/proton-archives" \
    "$runtime_work/components/Steam/compatibilitytools.d"
cp "$source/packaging/flatpak/launch-fixture.nsi" "$runtime_work/game-fixture/"
(cd "$runtime_work/game-fixture" && makensis launch-fixture.nsi)
test -s "$runtime_work/game-fixture/launch-fixture.exe"
runtime_args=(--filesystem="$runtime_work:rw" --socket=x11 --nosocket=wayland --nosocket=fallback-x11)
# A local Unix-path EXE is launched through umu.exe, unlike the built-in cmd.exe.
# Use a real X11 session on the existing virtual display infrastructure.
xvfb-run -a flatpak --user run "${runtime_args[@]}" \
    --command=python3 io.github.JstexKU.GameUnfold /app/share/gameunfold/runtime-integration.py \
    online "$runtime_work" 2>&1 | tee "$work/reports/runtime-online.txt"
xvfb-run -a flatpak --user run "${runtime_args[@]}" --unshare=network \
    --command=python3 io.github.JstexKU.GameUnfold /app/share/gameunfold/runtime-integration.py \
    offline "$runtime_work" 2>&1 | tee "$work/reports/runtime-offline.txt"

# Render with Mesa software Vulkan/GL in a virtual X11 display; never claim
# that software rendering validates the host's NVIDIA/AMD hardware.
xvfb-run -a flatpak --user run --unshare=network --socket=x11 --nosocket=wayland \
    --nosocket=pulseaudio --env=LIBGL_ALWAYS_SOFTWARE=1 --env=FLATPAK_GL_DRIVERS=default \
    --command=python3 io.github.JstexKU.GameUnfold /app/share/gameunfold/graphics-smoke.py \
    2>&1 | tee "$work/reports/graphics-smoke.txt"

# The runtime's VulkanLayer extension point mounts signed MangoHud from Flathub.
# Require its actual Vulkan layer to load; do not infer overlay availability
# from the wrapper alone. No host config grant or unrestricted D-Bus access.
xvfb-run -a flatpak --user run --unshare=network --socket=x11 --nosocket=wayland \
    --env=LIBGL_ALWAYS_SOFTWARE=1 --env=MANGOHUD=1 --env=MANGOHUD_CONFIG=no_display=1 \
    --command=python3 io.github.JstexKU.GameUnfold /app/share/gameunfold/media-smoke.py \
    2>&1 | tee "$work/reports/media-smoke.txt"

# Export the exact accepted commit as a development bundle, then install the
# bundle itself and verify the installed OSTree commit and basic smoke again.
app=io.github.JstexKU.GameUnfold
revision=$(cat "$work/reports/source-revision.txt")
[[ "$revision" =~ ^[0-9a-f]{40}$ ]]
commit=$(flatpak --user info --show-commit "$app")
[[ "$commit" =~ ^[0-9a-f]{64}$ ]]
mkdir "$work/bundle"
name="GameUnfold-development-${revision:0:12}-x86_64.flatpak"
flatpak build-bundle --arch=x86_64 "$work/repo" "$work/bundle/$name" "$app" master
test -s "$work/bundle/$name"
flatpak --user uninstall --noninteractive -y "$app"
flatpak --user install --noninteractive --no-deps --no-related -y --bundle "$work/bundle/$name"
test "$(flatpak --user info --show-commit "$app")" = "$commit"
flatpak --user info --show-permissions "$app" > "$work/reports/bundle-permissions.txt"
cmp "$work/reports/permissions.txt" "$work/reports/bundle-permissions.txt"
flatpak --user run "${sandbox_args[@]}" --env=QT_QPA_PLATFORM=offscreen --command=python3 "$app" \
    /app/share/gameunfold/smoke.py | tee "$work/reports/bundle-smoke.txt"
printf '%s\n' "$commit" > "$work/bundle/ostree-commit.txt"
cp "$work/reports/source-revision.txt" "$work/bundle/"
cp "$source/packaging/portable/FLATPAK-TEST.md" "$work/bundle/README.md"
(cd "$work/bundle"; sha256sum "$name" > SHA256SUMS; sha256sum -c SHA256SUMS)
printf 'Bundle: %s\nBytes: %s\nOSTree commit: %s\nPASS: identical exported bundle installed and smoke-tested\n' \
    "$name" "$(stat -c %s "$work/bundle/$name")" "$commit" | tee "$work/reports/bundle-report.txt"
