#!/usr/bin/env bash
# Disposable container acceptance only; never run this on a host.
set -euo pipefail
export LC_ALL=C
mode=${1:?expected test mode: negative or positive}
case "$mode" in negative|positive) ;; *) exit 1;; esac
test "$(id -u)" = 0
test -f /run/.containerenv
test "$(uname -m)" = x86_64
. /etc/os-release
test "$ID" = arch
test -d /bundle/repository && test -d /bundle/application
# Require the container to have no non-loopback network interface.
test "$(ls /sys/class/net)" = lo
cd /bundle/repository
sha256sum -c SHA256SUMS >/dev/null
cd /bundle/application
sha256sum -c SHA256SUMS
shopt -s nullglob
packages=(gameunfold-*-1-x86_64.pkg.tar.zst)
test "${#packages[@]}" = 1
package="/bundle/application/${packages[0]}"
test -f "$package" && test ! -L "$package"
test ! -e "$package.sig"
# Use a disposable signing key solely for this exact CI-built application.
# Do not import this key on the host or distribute it as a release key.
pacman-key --init
pacman-key --populate archlinux
signing=$(mktemp -d)
chmod 700 "$signing"
trap 'rm -rf -- "$signing"' EXIT
gpg --homedir "$signing" --batch --passphrase '' --quick-generate-key 'GameUnfold ephemeral CI fixture' ed25519 sign 1d
fingerprint=$(gpg --homedir "$signing" --batch --with-colons --list-secret-keys | awk -F: '$1=="fpr" && !seen++ {print $10}')
[[ "$fingerprint" =~ ^[A-F0-9]{40}$ ]]
gpg --homedir "$signing" --batch --export "$fingerprint" > "$signing/public.gpg"
pacman-key --add "$signing/public.gpg"
pacman-key --lsign-key "$fingerprint"
cp "$package" "$signing/"
fixture="$signing/${packages[0]}"
gpg --homedir "$signing" --batch --local-user "$fingerprint" --detach-sign "$fixture"
# Test a genuine libalpm transaction in the container's own filesystem.
# The bundle excludes host graphics implementations by design; a bare Arch
# image may lack these providers. Test the conditional dependency closure
# without pretending that an absent driver is installed.
cat > /tmp/gu-offline.conf <<'EOF'
[options]
Architecture = x86_64
SigLevel = Required DatabaseOptional TrustedOnly
LocalFileSigLevel = Required TrustedOnly
[gameunfold-offline]
Server = file:///bundle/repository
EOF
p=(pacman --config /tmp/gu-offline.conf)
"${p[@]}" -Sy --noconfirm
# A base container does not satisfy the host graphics contract. Fail closed
# rather than using --assume-installed or disabling signature checks.
if ! "${p[@]}" -T vulkan-driver lib32-vulkan-driver; then
  test "$mode" = negative || { echo "Positive fixture lacks required Vulkan providers" >&2; exit 1; }
  echo "Bare Arch image lacks host graphics providers; checking refusal path"
  if bash /preflight.sh /bundle; then
    echo "Preflight unexpectedly accepted missing host graphics" >&2
    exit 1
  else
    status=$?
    test "$status" = 2
  fi
  printf '%s\n' 'PASS: missing host Vulkan providers rejected without installation.' > /output/offline-refusal-report.txt
  cat /output/offline-refusal-report.txt
  exit 0
fi
test "$mode" = positive || { echo "Negative fixture unexpectedly has graphics providers" >&2; exit 1; }
bash /preflight.sh /bundle --plan > /output/offline-transaction-plan.txt
grep -q '^umu-launcher|' /output/offline-transaction-plan.txt
# Real installer must refuse the unsigned original even on a compatible host.
if bash /install.sh /bundle --apply; then
  echo "Unsigned package unexpectedly accepted" >&2; exit 1
else
  test "$?" = 2
fi
mkdir /tmp/gu-signed-bundle
cp -a /bundle/application /bundle/repository /tmp/gu-signed-bundle/
cp "$fixture.sig" /tmp/gu-signed-bundle/application/
# Corrupt a copy of the signature and require refusal before package mutation.
cp "$fixture.sig" /tmp/gu-good.sig
printf 'invalid signature\n' > "/tmp/gu-signed-bundle/application/${packages[0]}.sig"
"${p[@]}" -Q > /tmp/gu-before.txt
if bash /install.sh /tmp/gu-signed-bundle --apply; then
  echo "Invalid signature unexpectedly accepted" >&2; exit 1
else
  test "$?" = 2
fi
test "$("${p[@]}" -Q)" = "$(cat /tmp/gu-before.txt)"
cp /tmp/gu-good.sig "/tmp/gu-signed-bundle/application/${packages[0]}.sig"
# Supply only the final transaction confirmation to the interactive installer.
printf 'y\n' | bash /install.sh /tmp/gu-signed-bundle --apply
"${p[@]}" -Q > /tmp/gu-after.txt
# Confirm every original package is still installed at its original version.
awk 'NR==FNR {old[$1]=$2; next} $1 in old {if(old[$1]!=$2) bad=1; delete old[$1]} END {exit (bad || length(old)>0)}' /tmp/gu-before.txt /tmp/gu-after.txt
"${p[@]}" -Q gameunfold umu-launcher
export QT_QPA_PLATFORM=offscreen HOME=/tmp/gu-test-home
mkdir -p "$HOME"
# The application itself is never run as root.
id nobody >/dev/null
chown nobody "$HOME"
runuser -u nobody -- env HOME="$HOME" QT_QPA_PLATFORM=offscreen /usr/bin/python -I -c 'import gameunfold.ui.app as app; import libtorrent; from PySide6.QtWidgets import QApplication; q=QApplication([]); assert not app.application_icon().isNull(); print("Offline Qt import and icon passed")'
"${p[@]}" -R --noconfirm gameunfold
if "${p[@]}" -Q gameunfold; then exit 1; fi
"${p[@]}" -U --noconfirm "$fixture"
"${p[@]}" -Q gameunfold
printf '%s\n' 'PASS: offline signed CI fixture install, Qt import, removal and reinstall.' 'PASS: original installed package versions preserved.' 'PASS: unsigned and invalid application signatures refused.' > /output/offline-install-report.txt
cat /output/offline-install-report.txt
