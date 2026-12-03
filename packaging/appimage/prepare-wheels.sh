#!/usr/bin/env bash
# Called under the existing runner cache lock.
set -euo pipefail
export LC_ALL=C.UTF-8
requirements=/portable/wheel-requirements.txt
key=$(sha256sum "$requirements")
key=${key%% *}
base=/wheel-cache
dest="$base/cp312-x86_64-$key"
mkdir -p "$base"
valid() {
  test -d "$dest" && test -s "$dest/SHA256SUMS" &&
    (cd "$dest"; sha256sum -c SHA256SUMS) &&
    python3 -m pip --disable-pip-version-check download --no-index --find-links "$dest" --only-binary=:all: --dest /tmp/gu-wheel-validation -r "$requirements"
}
if valid; then
  echo "Using complete local wheelhouse"
else
  stage=$(mktemp -d "$base/.stage.XXXXXXXX")
  trap 'rm -rf -- "$stage"' EXIT
  # The previous complete wheelhouse contains the exact pinned Essentials
  # and Shiboken wheels. Re-resolve only the smaller set without network.
  legacy_key=$(printf 'setuptools>=69\nwheel\nPySide6==6.12.0\n' | sha256sum)
  legacy="$base/cp312-x86_64-${legacy_key%% *}"
  if [[ -d "$legacy" && ! -L "$legacy" && -s "$legacy/SHA256SUMS" ]] &&
      (cd "$legacy"; sha256sum -c SHA256SUMS) &&
      python3 -m pip --disable-pip-version-check download --no-index \
        --find-links "$legacy" --only-binary=:all: --dest "$stage" -r "$requirements"; then
    echo "Reused verified wheels from previous full Qt cache"
  else
    rm -f -- "$stage/"*.whl
    for attempt in 1 2 3; do
      if python3 -m pip --disable-pip-version-check download --only-binary=:all: --timeout 30 --retries 5 --dest "$stage" -r "$requirements"; then
        break
      fi
      test "$attempt" -lt 3 || exit 1
      sleep "$((attempt * 5))"
    done
  fi
  (cd "$stage"; sha256sum *.whl > SHA256SUMS; sha256sum -c SHA256SUMS)
  if test -e "$dest"; then rm -rf -- "$dest"; fi
  mv "$stage" "$dest"
  valid
fi
printf '%s\n' "$dest" > /tmp/gu-wheelhouse-path
cp "$dest/SHA256SUMS" /work/reports/wheelhouse.sha256
