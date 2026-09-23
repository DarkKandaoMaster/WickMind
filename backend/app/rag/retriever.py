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
) -> list[Hit]:
    """topic_id 不为空时只在该知识点的文档里找（chunk.topic_id = 来源文件名去后缀，见 chunker）。"""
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
    )


def format_references(hits: list[Hit]) -> str:
    """给模型看的参考资料块。"""
    lines = []
    for i, h in enumerate(hits, start=1):
        loc = f"第 {h.chunk.page} 页" if h.chunk.page else h.chunk.heading
        lines.append(f"[{i}] 《{h.chunk.title}》· {loc}\n{h.chunk.text}")
    return "\n\n".join(lines)


def to_citation(h: Hit) -> dict:
    """给前端与数据库的引用对象。"""
    c = h.chunk
    snippet = c.text.strip().replace("\n", " ")
    return {
        "source": c.source,
        "topic_id": c.topic_id,
        "title": c.title,
        "heading": c.heading,
        "page": c.page,
        "snippet": snippet[:120] + ("…" if len(snippet) > 120 else ""),
        "score": round(h.score, 3),
    }
