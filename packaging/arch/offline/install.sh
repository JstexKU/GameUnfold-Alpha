#!/usr/bin/env bash
# Development installer: requires an independently trusted application signature.
set -euo pipefail
export LC_ALL=C
bundle=${1:?Usage: bash install.sh BUNDLE_DIRECTORY [--check|--apply]}
mode=${2:---check}
case "$mode" in --check|--apply) ;; *) exit 1;; esac
scripts=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
bundle=$(cd -- "$bundle" && pwd)
if [[ "$mode" = --check ]]; then
  exec bash "$scripts/preflight.sh" "$bundle"
fi
test "$(id -u)" = 0 || { echo "Explicit --apply requires root" >&2; exit 2; }
# Never import or trust a supplied key automatically.
shopt -s nullglob
apps=("$bundle"/application/gameunfold-*-1-x86_64.pkg.tar.zst)
test "${#apps[@]}" = 1
app="${apps[0]}"
test -f "$app" && test ! -L "$app"
test -f "$app.sig" && test ! -L "$app.sig" || { echo "Trusted application signature required; unsigned development package refused" >&2; exit 2; }
work=$(mktemp -d /tmp/gu-install.XXXXXXXX)
chmod 700 "$work"
trap 'rm -rf -- "$work"' EXIT
# Copy verified inputs into a private root-owned staging area.
mkdir "$work/bundle"
test -d "$bundle/application" && test ! -L "$bundle/application"
test -d "$bundle/repository" && test ! -L "$bundle/repository"
cp -R --no-preserve=ownership,mode -- "$bundle/application" "$bundle/repository" "$work/bundle/"
if [[ -n "$(find "$work/bundle" -type l ! -name gameunfold-offline.db ! -name gameunfold-offline.files -print -quit)" ]]; then
  echo "Unexpected symbolic link in bundle" >&2; exit 2
fi
app="$work/bundle/application/${app##*/}"
verify_signature() {
  local status
  status=$(gpg --homedir /etc/pacman.d/gnupg --batch --no-auto-key-retrieve --status-fd 1 --verify "$1.sig" "$1") || return 1
  grep -q '^\[GNUPG:\] VALIDSIG ' <<< "$status" || return 1
  grep -Eq '^\[GNUPG:\] TRUST_(FULLY|ULTIMATE)( |$)' <<< "$status" || return 1
  if grep -Eq '^\[GNUPG:\] (BADSIG|ERRSIG|EXPSIG|EXPKEYSIG|REVKEYSIG|KEYREVOKED|KEYEXPIRED|SIGEXPIRED)( |$)' <<< "$status"; then return 1; fi
}
verify_signature "$app" || { echo "Application signature is not trusted" >&2; exit 2; }
bash "$scripts/preflight.sh" "$work/bundle" --plan > "$work/plan"
cat > "$work/pacman.conf" <<'EOF'
[options]
Architecture = x86_64
SigLevel = Required DatabaseOptional TrustedOnly
LocalFileSigLevel = Required TrustedOnly
EOF
# No sync repositories, no system configuration edits, no dependency bypass.
p=(pacman --config "$work/pacman.conf")
targets=()
: > "$work/expected"
while IFS='|' read -r name version extra; do
  [[ -z "$extra" && "$name" =~ ^[a-z0-9@._+:-]+$ && -n "$version" ]]
  if "${p[@]}" -Q "$name" >/dev/null 2>&1; then
    echo "Installed dependency changed since preflight: $name" >&2; exit 2
  fi
  matches=()
  for candidate in "$work/bundle/repository/$name-"*.pkg.tar.zst "$work/bundle/repository/$name-"*.pkg.tar.xz; do
    if [[ "$("${p[@]}" -Qp "$candidate" 2>/dev/null)" = "$name $version" ]]; then matches+=("$candidate"); fi
  done
  test "${#matches[@]}" = 1
  verify_signature "${matches[0]}"
  targets+=("${matches[0]}")
  printf '%s|%s\n' "$name" "$version" >> "$work/expected"
done < "$work/plan"
app_info=$("${p[@]}" -Qp "$app")
read -r name version <<< "$app_info"
test "$name" = gameunfold
if current=$("${p[@]}" -Q gameunfold 2>/dev/null); then
  test "$(vercmp "$version" "${current#gameunfold }")" -ge 0 || { echo "Refusing application downgrade" >&2; exit 2; }
fi
targets+=("$app")
printf '%s|%s\n' "$name" "$version" >> "$work/expected"
"${p[@]}" -Up --print-format '%n|%v' "${targets[@]}" | sort > "$work/actual"
sort "$work/expected" > "$work/expected.sorted"
test "$(cat "$work/actual")" = "$(cat "$work/expected.sorted")" || { echo "Transaction differs from preflight" >&2; exit 2; }
"${p[@]}" -Q > "$work/before"
echo "Exact local transaction (review before accepting):"
cat "$work/actual"
# Interactive confirmation is deliberate. Never automatically approve removals.
"${p[@]}" -U "${targets[@]}"
"${p[@]}" -Q > "$work/after"
awk 'NR==FNR {if($1!="gameunfold") old[$1]=$2; next} $1 in old {if(old[$1]!=$2) bad=1; delete old[$1]} END {exit (bad || length(old)>0)}' "$work/before" "$work/after"
"${p[@]}" -Q gameunfold umu-launcher
echo "Offline installation complete."
