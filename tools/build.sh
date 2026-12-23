#!/bin/sh
# Builds the wasm modules into web/.
set -eu
cd "$(dirname "$0")/.."
PATH="$HOME/.blood/bin:$PATH"
for name in ${1:-game metal}; do
  blood build "$name.root" --emit cdylib --target wasm32-unknown-unknown -o "web/$name.wasm"
done
