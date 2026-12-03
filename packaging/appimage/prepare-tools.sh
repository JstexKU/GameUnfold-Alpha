#!/usr/bin/env bash
# Versioned upstream assets; SHA-256 values taken from GitHub release API.
set -euo pipefail
cache=/appimage-tools
mkdir -p "$cache"
fetch() {
    local url=$1 hash=$2 name=$3 target
    target="$cache/$name"
    if test -f "$target" && printf '%s  %s\n' "$hash" "$target" | sha256sum -c; then
        return
    fi
    local temp
    temp=$(mktemp "$cache/.download.XXXXXXXX")
    if ! curl --fail --location --proto '=https' --proto-redir '=https' --connect-timeout 20 --max-time 180 --retry 4 --retry-all-errors --output "$temp" "$url"; then
        rm -f -- "$temp"
        return 1
    fi
    if ! printf '%s  %s\n' "$hash" "$temp" | sha256sum -c; then
        rm -f -- "$temp"
        return 1
    fi
    chmod 755 "$temp"
    mv -- "$temp" "$target"
}
fetch https://github.com/AppImage/appimagetool/releases/download/1.9.1/appimagetool-x86_64.AppImage ed4ce84f0d9caff66f50bcca6ff6f35aae54ce8135408b3fa33abfc3cb384eb0 appimagetool-1.9.1
fetch https://github.com/AppImage/type2-runtime/releases/download/20251108/runtime-x86_64 2fca8b443c92510f1483a883f60061ad09b46b978b2631c807cd873a47ec260d runtime-20251108
(cd "$cache"; sha256sum appimagetool-1.9.1 runtime-20251108) > /work/reports/appimage-tools.sha256
