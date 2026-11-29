#!/usr/bin/env bash
# 一条视频从渲染到交付：render → finish（响度 / 体积）→ 抽帧 → 封面与清单。配音另跑 scripts/tts.py。
#   bash scripts/build.sh sorting-p2 [名字=帧号 ...]
set -euo pipefail
cd "$(dirname "$0")/.."
id="$1"; shift
python scripts/sync_assets.py >/dev/null
npx remotion render src/index.ts "$id" "out/$id.mp4" --concurrency=8 --log=error
python scripts/finish.py "$id"
python scripts/grab_frames.py "$id" "$@"
python scripts/build_index.py
