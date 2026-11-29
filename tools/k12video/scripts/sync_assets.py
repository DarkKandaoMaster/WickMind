"""把各条视频片头用的场景插画从课程包复制到 public/img/<id>.webp（public/img 不入 git）。
    python scripts/sync_assets.py
"""
import shutil
from pathlib import Path

import yaml

PROJ = Path(__file__).resolve().parents[1]
PACK = PROJ.parents[1] / "packs" / "k12-ai"
cfg = yaml.safe_load((PROJ / "videos.yaml").read_text(encoding="utf-8"))
out = PROJ / "public" / "img"
out.mkdir(parents=True, exist_ok=True)
for v in cfg["videos"]:
    src = PACK / v["bg"]
    dst = out / f"{v['id']}{src.suffix}"
    shutil.copyfile(src, dst)
    print(f"{v['id']}: {v['bg']} → public/img/{dst.name}")
