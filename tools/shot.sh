#!/bin/bash
# bash tools/shot.sh URL 输出.png [Budget毫秒 [宽 [高]]]
set -eu
if (( $# < 2 || $# > 5 )); then
  echo "用法：bash tools/shot.sh URL 输出.png [Budget [W [H]]]" >&2; exit 2
fi
edge="/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge"
if [[ ! -x "$edge" ]]; then echo "缺少 Microsoft Edge：$edge" >&2; exit 1; fi
profile=$(mktemp -d "${TMPDIR:-/tmp}/edge-prof-XXXXXXXX")
trap '/usr/bin/trash "$profile"' EXIT
out=$2
[[ "$out" = /* ]] || out="$PWD/$out"
"$edge" --headless=new --disable-gpu --hide-scrollbars --no-first-run --no-default-browser-check \
  "--user-data-dir=$profile" "--window-size=${4:-1400},${5:-900}" \
  "--virtual-time-budget=${3:-15000}" "--screenshot=$out" "$1"
[[ -s "$out" ]] || { echo "NOSHOT" >&2; exit 1; }
echo "SHOT $out $(stat -f %z "$out") bytes"
