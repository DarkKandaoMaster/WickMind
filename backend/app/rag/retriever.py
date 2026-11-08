"""检索入口：问题 → 向量 → 按学段过滤的 top-k 块。没有索引时安静地返回空。"""

from __future__ import annotations

import logging

from ..config import get_settings
from .embeddings import embed_query
from .index import Hit, VectorIndex

log = logging.getLogger("wickmind.rag")

_cache: dict[str, VectorIndex | None] = {}


def get_index(pack_id: str) -> VectorIndex | None:
    if pack_id not in _cache:
        idx = VectorIndex.load(pack_id)
        if idx is None:
            log.warning("课程包 %s 没有向量索引（先在 backend/ 下运行 python -m scripts.ingest）", pack_id)
        _cache[pack_id] = idx
    return _cache[pack_id]


def invalidate(pack_id: str | None = None) -> None:
    if pack_id is None:
        _cache.clear()
    else:
        _cache.pop(pack_id, None)


async def retrieve(
    pack_id: str,
    query: str,
    *,
    profile_id: str | None = None,
    top_k: int | None = None,
    min_score: float | None = None,
    topic_id: str | None = None,
    textbook_id: str | None = None,
) -> list[Hit]:
    """topic_id 不为空时只在该知识点的块里找（讲义 md = 文件名；教材 / 课件 / 源代码 = sources.yaml + syllabus 推算的知识点）。
    textbook_id 不为空时别的教材的教材块不参与、本教材的块优先（见 VectorIndex.search）。"""
    idx = get_index(pack_id)
    if idx is None or len(idx) == 0 or not query.strip():
        return []
    s = get_settings().rag
    vec = await embed_query(query)
    return idx.search(
        vec,
        profile_id=profile_id,
        top_k=top_k if top_k is not None else s.top_k,
        min_score=min_score if min_score is not None else s.min_score,
        topic_ids={topic_id} if topic_id else None,
        query_text=query,
        textbook_id=textbook_id,
    )


def reference_label(c) -> str:
    """一条参考资料的出处文案（给模型看，也是前端 title 之外的定位）。

    教材："教材 5.5.1 遍历二叉树 · 第 148 页"；课件："第5章课件 · 第 40 页"；
    源代码："算法 5.3 按照先序遍历的顺序建立二叉链表 · 源代码"；自写讲义："《标题》· 小节"。
    """
    kind = getattr(c, "kind", "notes") or "notes"
    loc = f"第 {c.page} 页" if c.page else c.heading
    if kind in ("textbook", "slides", "code"):
        return f"{c.title} · {loc}" if loc else c.title
    return f"《{c.title}》· {loc}"


def format_references(hits: list[Hit]) -> str:
    """给模型看的参考资料块。"""
    return "\n\n".join(f"[{i}] {reference_label(h.chunk)}\n{h.chunk.text}" for i, h in enumerate(hits, start=1))


def to_citation(h: Hit) -> dict:
    """给前端与数据库的引用对象。kind = notes / textbook / slides / code（前端可按类型给小图标；旧消息里没有这个键）。"""
    c = h.chunk
    snippet = c.text.strip().replace("\n", " ")
    return {
        "source": c.source,
        "topic_id": c.topic_id,
        "title": c.title,
        "heading": c.heading,
        "page": c.page,
        "kind": getattr(c, "kind", "notes") or "notes",
        "textbook_id": getattr(c, "textbook_id", None),
        "snippet": snippet[:120] + ("…" if len(snippet) > 120 else ""),
        "score": round(h.score, 3),
    }
