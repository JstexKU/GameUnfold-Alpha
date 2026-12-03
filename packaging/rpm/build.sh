#!/usr/bin/env bash
set -euo pipefail
export LC_ALL=C.UTF-8
test "$(id -u)" -ne 0
output=$(realpath "${1:?output directory}")
archive=$(realpath "${2:?source archive}")
revision=${3:?revision}
[[ "$revision" =~ ^[0-9a-f]{40}$ ]]
work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
mkdir -p "$work/source" "$work/stage/opt/gameunfold" "$work/stage/usr/bin" "$work/rpm"
tar -xf "$archive" -C "$work/source"
cd "$work/source"
version=$(python3 -c 'import tomllib; print(tomllib.load(open("pyproject.toml","rb"))["project"]["version"])')
if [[ "$version" =~ ^([0-9]+(\.[0-9]+)+)a([1-9][0-9]*)$ ]]; then
  base_version=${BASH_REMATCH[1]}
  version="$base_version~alpha${BASH_REMATCH[3]}"
  test "$(rpm --eval "%{lua:print(rpm.vercmp(\"$version\", \"$base_version\"))}")" = -1
elif [[ ! "$version" =~ ^[0-9]+(\.[0-9]+)+$ ]]; then
  echo "Unsupported project version: $version" >&2
  exit 1
fi
test "$(uname -m)" = x86_64
SECONDS=0
python3 packaging/qt-audit/prepare-native-project.py prepare .
python3 -m venv "$work/venv"
mkdir "$work/qt-wheels"
"$work/venv/bin/python" -m pip download --disable-pip-version-check --no-deps --only-binary=:all: --dest "$work/qt-wheels" 'PySide6-Essentials==6.12.0' 'shiboken6==6.12.0'
python3 packaging/rpm/prune-qt.py verify-wheels "$work/qt-wheels"
"$work/venv/bin/python" -m pip install --disable-pip-version-check --no-index --no-deps --target "$work/stage/opt/gameunfold/python" "$work/qt-wheels/"*.whl
"$work/venv/bin/python" -m pip install --disable-pip-version-check --no-deps --target "$work/stage/opt/gameunfold/python" .
python3 packaging/qt-audit/prepare-native-project.py verify "$work/stage/opt/gameunfold/python"
python3 packaging/rpm/prune-qt.py prune "$work/stage/opt/gameunfold/python" "$work/qt-wheels" "$output/qt-pruning.json"
install -m644 packaging/appimage/qt-pruning-manifest.json "$work/stage/opt/gameunfold/qt-pruning-manifest.json"
echo "Python staging: ${SECONDS}s"
find "$work/stage/opt/gameunfold/python" -type d -name __pycache__ -prune -exec rm -rf {} +
rm -rf "$work/stage/opt/gameunfold/python/bin"
cat > "$work/stage/usr/bin/gameunfold" <<'EOF'
#!/bin/sh
exec /usr/bin/python3 -I -c 'import sys; sys.path.insert(0, "/opt/gameunfold/python"); from gameunfold.ui.app import main; sys.exit(main())' "$@"
EOF
chmod 755 "$work/stage/usr/bin/gameunfold"
install -Dm644 packaging/linux/gameunfold.desktop "$work/stage/usr/share/applications/gameunfold.desktop"
install -Dm644 src/gameunfold/assets/gameunfold.svg "$work/stage/usr/share/icons/hicolor/scalable/apps/gameunfold.svg"
install -Dm644 LICENSE "$work/stage/usr/share/licenses/gameunfold/LICENSE"
cmp LICENSE "$work/stage/usr/share/licenses/gameunfold/LICENSE"
printf '%s\n' "$revision" > "$work/stage/opt/gameunfold/source-revision"
SECONDS=0
rpmbuild -bb --define "_binary_payload w3T0.zstdio" --define "_topdir $work/rpm" --define "gu_version $version" --define "gu_stage $work/stage" packaging/rpm/gameunfold.spec
echo "Main RPM packaging: ${SECONDS}s"
cp "$work/rpm/RPMS/x86_64/"*.rpm "$output/"
rpm -qip "$output/"*.rpm
rpm -qlp "$output/"*.rpm > "$output/rpm-payload-paths.txt"
grep -Fx /opt/gameunfold/qt-pruning-manifest.json "$output/rpm-payload-paths.txt"
grep -Fx /usr/share/licenses/gameunfold/LICENSE "$output/rpm-payload-paths.txt"
upgrade=$(realpath "${4:?test upgrade directory}")
printf '%s\n' "$revision" > "$work/stage/opt/gameunfold/ci-upgrade-marker"
SECONDS=0
rpmbuild -bb --define "_binary_payload w1T0.zstdio" --define "_topdir $work/rpm" --define "gu_version $version" --define "gu_stage $work/stage" --define "gu_ci_suffix .ci1" --define "gu_ci_upgrade 1" packaging/rpm/gameunfold.spec
echo "Test RPM packaging: ${SECONDS}s"
cp "$work/rpm/RPMS/x86_64/"*.ci1.x86_64.rpm "$upgrade/"
(cd "$upgrade"; sha256sum *.rpm > SHA256SUMS)

for package in "$output/"*.rpm "$upgrade/"*.rpm; do
  rpm -qp --qf '%{NAME} %{VERSION}-%{RELEASE}: %{PAYLOADCOMPRESSOR} %{PAYLOADFLAGS}\n' "$package"
  du -h "$package"
done

test "$(rpm -qp --qf '%{PAYLOADCOMPRESSOR} %{PAYLOADFLAGS}' "$output/"*.rpm)" = "zstd 3T0"
test "$(rpm -qp --qf '%{PAYLOADCOMPRESSOR} %{PAYLOADFLAGS}' "$upgrade/"*.rpm)" = "zstd 1T0"
stat -c 'RPM package bytes: %s' "$output/"*.rpm
