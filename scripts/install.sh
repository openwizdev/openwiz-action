#!/usr/bin/env bash
set -euo pipefail

version=0.1.3
url="https://github.com/openwizdev/OpenWiz/releases/download/v$version"
stage=$(mktemp -d "$RUNNER_TEMP/setup-openwiz.XXXXXXXX")
trap 'rm -rf "$stage"' EXIT

download() {
  curl -q --fail --silent --show-error --location --proto '=https' --proto-redir '=https' \
    --connect-timeout 10 --max-time 60 --output "$stage/$1" "$url/$1"
}

download SHA256SUMS
