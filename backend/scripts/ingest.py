"""构建课程包向量索引。

用法（在 backend/ 目录下）：
  python -m scripts.ingest                         # 默认课程包（settings.toml 的 default_pack），增量（块文本没变就复用旧向量）
  python -m scripts.ingest --pack data-structures  # 指定课程包
  python -m scripts.ingest --pack k12-ai --textbooks gz-zj-xb4,ys-xxkj-g5 --dry-run   # 教材 PDF 入库（all = 全部带 pdf 的）
  python -m scripts.ingest --force                 # 全量重建
  python -m scripts.ingest --chapters 5            # 外部资料（教材 / 课件 / 源代码）只入第 5 章；可写多个：--chapters 5 6
  python -m scripts.ingest --dry-run --chapters 5  # 只切块并打印统计与随机 10 块，不调 embedding、不写索引
  python -m scripts.ingest --query "中序遍历的非递归算法" --profile undergrad   # 建完顺手查一下
  python -m scripts.ingest --query-only --query "…"  # 不重建，直接查现有索引
"""

from __future__ import annotations

import argparse
import asyncio
import logging
import random
import sys
from collections import Counter

from app.config import get_settings
from app.packs.loader import default_pack_id, get_pack
from app.rag.ingest import build_index, collect_chunks
from app.rag.retriever import invalidate, retrieve


def _dry_run(pack, chapters, sample: int, seed: int, textbooks) -> None:
    chunks, files = collect_chunks(pack, chapters=chapters, textbooks=textbooks)
    print(f"{pack.id}: 共 {len(chunks)} 块，来自 {len(files)} 个文件（dry-run，不调 embedding、不写索引）")
    by_kind = Counter(c.kind for c in chunks)
    print("按类型：" + "，".join(f"{k} {v}" for k, v in sorted(by_kind.items())))
    by_source: dict[str, list] = {}
    for c in chunks:
        by_source.setdefault(c.source, []).append(c)
    groups = Counter()
    for src, cs in by_source.items():
        kind = cs[0].kind
        if kind == "code":
            groups[f"code: {src.rsplit('/', 2)[-2]}"] += len(cs)
        else:
            pages = sorted({c.page for c in cs if c.page is not None})
            span = f"，页 {pages[0]}～{pages[-1]}（{len(pages)} 页）" if pages else ""
            print(f"  [{kind}] {src}：{len(cs)} 块{span}")
    for g, n in sorted(groups.items()):
        print(f"  [{g}]：{n} 块")
    code_files = len({c.source for c in chunks if c.kind == 'code'})
    if code_files:
        print(f"  源代码文件 {code_files} 份")
    by_topic = Counter(c.topic_id for c in chunks)
    print("按知识点：" + "，".join(f"{t} {n}" for t, n in sorted(by_topic.items())))
    rng = random.Random(seed)
    print(f"\n随机 {min(sample, len(chunks))} 块（seed={seed}）：")
    for c in rng.sample(chunks, min(sample, len(chunks))):
        head = c.text.replace("\n", " ")[:80]
        print(f"- [{c.kind}] {c.title} | {c.heading} | page={c.page} | topic={c.topic_id}\n    {head}")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--pack", default=None, help="课程包 id，默认 settings.toml 的 default_pack")
    ap.add_argument("--textbooks", default=None,
                    help="教材 PDF 入库：逗号分隔的教材 id，或 all；不写 = 沿用上次索引里的教材")
    ap.add_argument("--force", action="store_true")
    ap.add_argument("--chapters", type=int, nargs="+", default=None, help="外部资料只入这些章（覆盖 sources.yaml）")
    ap.add_argument("--dry-run", action="store_true", help="只切块、打印统计，不调 embedding、不写索引")
    ap.add_argument("--sample", type=int, default=10, help="dry-run 打印的随机块数")
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--query", default=None)
    ap.add_argument("--query-only", action="store_true", help="不重建索引，只查询")
    ap.add_argument("--profile", default=None)
    args = ap.parse_args()

    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
    logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(name)s: %(message)s")
    logging.getLogger("wickmind").setLevel(logging.INFO)
    pack = get_pack(args.pack or default_pack_id())
    if args.dry_run:
        _dry_run(pack, args.chapters, args.sample, args.seed, args.textbooks)
        return
    if not args.query_only:
        idx = build_index(pack, force=args.force, chapters=args.chapters, textbooks=args.textbooks)
        print(f"{pack.id}: {len(idx)} 块 → data/index/{pack.id}/")
    if args.query:
        invalidate(pack.id)
        s = get_settings().rag
        hits = asyncio.run(retrieve(pack.id, args.query, profile_id=args.profile, top_k=s.top_k, min_score=0.0))
        for h in hits:
            c = h.chunk
            print(f"  {h.score:.3f}  [{c.kind}] {c.title} > {c.heading}  page={c.page}  topic={c.topic_id}")


if __name__ == "__main__":
    main()
