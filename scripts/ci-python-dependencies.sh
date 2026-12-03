#!/usr/bin/env bash
# Cache wheel downloads, not installed environments; each CI job uses a fresh venv.
set -euo pipefail
python_bin=$1
mode=${2:-full}
case "$mode" in full|native) ;; *) exit 2 ;; esac
abi=$("$python_bin" -c 'import sys; print(sys.implementation.cache_tag)')
cache="$HOME/.cache/gameunfold-ci/python-wheels/$abi"
mkdir -p "$cache"
exec 9>"$cache/lock"
flock 9
key=$(sha256sum pyproject.toml requirements/ci-tools.txt | sha256sum | cut -d ' ' -f1)
wheelhouse="$cache/$key"
verify() {
    [[ -d "$1" && ! -L "$1" && -f "$1/SHA256SUMS" ]] &&
        (cd "$1" && sha256sum --check --strict SHA256SUMS)
}
if ! verify "$wheelhouse"; then
    stage=$(mktemp -d "$cache/stage.XXXXXXXX")
    trap 'rm -rf -- "$stage"' EXIT
    # Resolve the real project requirements and dev extras, not a hand-maintained subset.
    # pip wheel may need build isolation; include setuptools/wheel for the later offline build.
    success=false
    for attempt in 1 2 3; do
        if "$python_bin" -m pip wheel --only-binary=:all: --retries 5 --timeout 30 \
            --wheel-dir "$stage" -c requirements/ci-tools.txt '.[dev]' 'setuptools>=69' wheel; then
            success=true
            break
        fi
        echo "Dependency resolution/download attempt $attempt failed" >&2
    done
    "$success"
    # Remove the locally built project wheel so only external dependencies are reused.
    rm -f -- "$stage"/gameunfold-*.whl
    (cd "$stage" && sha256sum -- *.whl > SHA256SUMS)
    verify "$stage"
    if [[ -e "$wheelhouse" || -L "$wheelhouse" ]]; then
        rm -rf -- "$wheelhouse"
    fi
    mv -- "$stage" "$wheelhouse"
else
    echo "Using verified dependency wheel cache: $abi/$key"
fi
"$python_bin" -m pip install --no-index --find-links "$wheelhouse" --only-binary=:all: \
    -c requirements/ci-tools.txt 'setuptools>=69' wheel
if [[ "$mode" = native ]]; then
    # Native jobs intentionally test host bindings without pulling in pip Qt.
    "$python_bin" -m pip install --no-index --find-links "$wheelhouse" --only-binary=:all: \
        -c requirements/ci-tools.txt pytest
    "$python_bin" -m pip install --no-index --no-build-isolation --no-deps -e .
else
    "$python_bin" -m pip install --no-index --find-links "$wheelhouse" --only-binary=:all: \
        --no-build-isolation -c requirements/ci-tools.txt -e '.[dev]'
    "$python_bin" -m pip check
fi
