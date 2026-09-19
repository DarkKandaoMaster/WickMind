"""构建课程包向量索引。

用法（在 backend/ 目录下）：
  python -m scripts.ingest            # 增量
  python -m scripts.ingest --force    # 全量重建
  python -m scripts.ingest --query "什么是排序" --profile p2   # 建完顺手查一下
"""

from __future__ import annotations

import argparse
import asyncio
import logging
import sys

from app.config import get_settings
from app.packs.loader import get_active_pack, load_pack
from app.rag.ingest import build_index
from app.rag.retriever import invalidate, retrieve


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--pack", default=None, help="课程包 id，默认 settings.toml 的 active_pack")
    ap.add_argument("--force", action="store_true")
    ap.add_argument("--query", default=None)
    ap.add_argument("--profile", default=None)
    args = ap.parse_args()

    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
    logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(name)s: %(message)s")
    logging.getLogger("wickmind").setLevel(logging.INFO)
    pack = load_pack(args.pack) if args.pack else get_active_pack()
    idx = build_index(pack, force=args.force)
    print(f"{pack.id}: {len(idx)} 块 → data/index/{pack.id}/")
    if args.query:
        invalidate(pack.id)
        s = get_settings().rag
        hits = asyncio.run(retrieve(pack.id, args.query, profile_id=args.profile, top_k=s.top_k, min_score=0.0))
        for h in hits:
            print(f"  {h.score:.3f}  {h.chunk.title} > {h.chunk.heading}  [{h.chunk.profile}]")


if __name__ == "__main__":
    main()
