#!/usr/bin/env bash
set -euo pipefail
umask 077

version=0.1.3
sums_sha=0f3210fba9243fc4e258258306d6ad4f028264868f20f15818d40dcc84447b45
url="https://github.com/openwizdev/OpenWiz/releases/download/v$version"

fail() {
  printf 'setup-openwiz: %s\n' "$1" >&2
  exit 1
}

case "$RUNNER_OS/$RUNNER_ARCH" in
  Linux/X64) target=x86_64-unknown-linux-gnu ;;
  Linux/ARM64) target=aarch64-unknown-linux-gnu ;;
  macOS/ARM64) target=aarch64-apple-darwin ;;
  *) fail "unsupported runner OS or architecture" ;;
esac
[[ "$RUNNER_TEMP" == /* && "$RUNNER_TEMP" != *[$'\r\n:']* ]] || fail "invalid runner temp path"
[[ -f "$GITHUB_PATH" ]] || fail "missing GITHUB_PATH file"

archive="openwiz-$version-$target.tar.gz"
cache="$RUNNER_TEMP/setup-openwiz-$version-$target"
[[ ! -L "$cache" && ( ! -e "$cache" || -d "$cache" ) ]] || fail "invalid cache directory"
stage=$(mktemp -d "$RUNNER_TEMP/setup-openwiz.XXXXXXXX")
trap 'rm -rf "$stage"' EXIT
trap 'exit 130' INT
trap 'exit 143' TERM
mkdir "$stage/assets"

fetch() {
  if [[ -d "$cache" ]]; then
    [[ -f "$cache/$1" && ! -L "$cache/$1" ]] || fail "incomplete cache"
    cp "$cache/$1" "$stage/assets/$1"
  else
    curl -q --fail --silent --show-error --location --proto '=https' --proto-redir '=https' \
      --connect-timeout 10 --max-time 60 --output "$stage/assets/$1" "$url/$1"
  fi
}

verify() {
  local digest
  digest=$(shasum -a 256 < "$stage/assets/$1")
  [[ "${digest%% *}" == "$2" ]] || fail "$1 verification failed"
}

fetch SHA256SUMS
verify SHA256SUMS "$sums_sha"
expected=$(awk -v name="$archive" '$2 == name { print $1 }' "$stage/assets/SHA256SUMS")
[[ "$expected" =~ ^[0-9a-f]{64}$ ]] || fail "expected one archive checksum"
fetch "$archive"
verify "$archive" "$expected"

mkdir "$stage/bin"
tar -xzf "$stage/assets/$archive" -C "$stage/bin"
[[ -x "$stage/bin/openwiz" && -d "$stage/bin/runtime" ]] || fail "incomplete release"
if [[ -d "$cache" ]]; then
  rm -rf "$stage/assets"
else
  mv "$stage/assets" "$cache"
fi
printf '%s\n' "$stage/bin" >> "$GITHUB_PATH"
trap - EXIT
printf 'Installed OpenWiz %s for %s\n' "$version" "$target" >&2

if [[ -n "${OPENWIZ_RUN:-}" ]]; then
  export PATH="$stage/bin:$PATH"
  exec python3 -I -c '
import os, shlex, sys
command = os.environ.pop("OPENWIZ_RUN")
if "\n" in command or "\r" in command:
    raise SystemExit("run expects one command")
try:
    argv = shlex.split(command)
except ValueError:
    raise SystemExit("run has invalid quoting")
if not argv or argv[0] != "openwiz":
    raise SystemExit("run must start with openwiz")
os.execv(sys.argv[1], argv)
' "$stage/bin/openwiz"
fi
