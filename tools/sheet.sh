#!/bin/sh
# Contact sheet of moments in the ride: tools/sheet.sh OUT.png SECONDS...
set -eu
cd "$(dirname "$0")/.."
out=$1; shift
mkdir -p .scratch
dir=$(mktemp -d .scratch/sheet.XXXXXX)
for t; do
  node tools/shot.mjs web "index.html?t=$t&hold" "$dir/$(printf %07.1f "$t").png" --size "${SIZE:-960x540}" --until globalThis.ride --wait 700 2>&1 | grep -v '404\|^wrote' | head -8 | sed "s/^/$t: /" || true
done
ffmpeg -v error -y -pattern_type glob -i "$dir/*.png" -vf "tile=${COLS:-3}x$(( ($# + ${COLS:-3} - 1) / ${COLS:-3} )):padding=4" -frames:v 1 "$out"
rm -r "$dir"
