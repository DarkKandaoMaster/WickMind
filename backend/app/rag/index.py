"""向量索引：data/index/<pack-id>/ 下的 vectors.npy + chunks.json + manifest.json。

进程内加载一次；余弦检索 = 归一化向量的点积，再加词法加权与按块类型（kind）的微调。
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, fields
from pathlib import Path

import numpy as np

from ..config import DATA_DIR
from .chunker import Chunk


def index_dir(pack_id: str) -> Path:
    return DATA_DIR / "index" / pack_id


_CJK = re.compile(r"[一-鿿]+")
_WORD = re.compile(r"[A-Za-z][A-Za-z0-9+#.\-]{1,}")
# 问句里的功能词与"要什么形式"的词，对定位知识点没有帮助
_STOP = set(
    "能不 不能 可不 不可 可以 怎么 是怎 么样 什么 为什 一下 一个 这个 那个 如何 请你 帮我 给我 我想 想看 看看 "
    "告诉 讲讲 讲解 讲一 一讲 教我 教教 解释 说说 说一 一说 介绍 演示 动画 游戏 练习 绘本 故事 做个 做一 "
    "用动 画演 示一 是什 么意 意思 的呢 吗？ 呢？ 啊？ 到底 究竟 还是 或者 就是 这是 那是 我们 你们 他们".split()
)


def lexical_terms(text: str) -> set[str]:
    """中文取 2-gram（去功能词），英文取整词（小写）。用于给向量分数做词法加权。"""
    terms: set[str] = set()
    for run in _CJK.findall(text):
        terms.update(run[i : i + 2] for i in range(len(run) - 1))
    terms.update(w.lower() for w in _WORD.findall(text))
    return terms - _STOP


def lexical_bonus(query_terms: set[str], chunk: Chunk) -> float:
    """标题/小节命中每个 +0.08，正文命中每个 +0.02，合计封顶 0.3。"""
    if not query_terms:
        return 0.0
    head = lexical_terms(f"{chunk.title} {chunk.heading}")
    body = lexical_terms(chunk.text)
    return min(0.3, 0.08 * len(query_terms & head) + 0.02 * len(query_terms & body))


# 按块类型微调（乘在"向量分 + 词法分"上）：自写讲义与教材优先于 PPT 碎句，避免课件页占满 top-k
KIND_WEIGHT = {"notes": 1.0, "textbook": 1.0, "code": 1.0, "slides": 0.97}
# 会话带教材时，本教材的块额外加权（同分时优先出本教材的页码）
OWN_TEXTBOOK_WEIGHT = 1.08

_CHUNK_FIELDS = {f.name for f in fields(Chunk)}


def chunk_from_dict(d: dict) -> Chunk:
    """兼容旧索引（没有 kind → notes）与将来多出来的字段（忽略）。"""
    return Chunk(**{k: v for k, v in d.items() if k in _CHUNK_FIELDS})


@dataclass
class Hit:
    chunk: Chunk
    score: float


class VectorIndex:
    def __init__(self, vectors: np.ndarray, chunks: list[Chunk], manifest: dict):
        self.vectors = vectors
        self.chunks = chunks
        self.manifest = manifest

    @classmethod
    def load(cls, pack_id: str) -> "VectorIndex | None":
        d = index_dir(pack_id)
        if not (d / "vectors.npy").exists() or not (d / "chunks.json").exists():
            return None
        vectors = np.load(d / "vectors.npy")
        chunks = [chunk_from_dict(c) for c in json.loads((d / "chunks.json").read_text(encoding="utf-8"))]
        manifest = {}
        if (d / "manifest.json").exists():
            manifest = json.loads((d / "manifest.json").read_text(encoding="utf-8"))
        return cls(vectors, chunks, manifest)

    @staticmethod
    def save(pack_id: str, vectors: np.ndarray, chunks: list[Chunk], manifest: dict) -> Path:
        d = index_dir(pack_id)
        d.mkdir(parents=True, exist_ok=True)
        np.save(d / "vectors.npy", vectors.astype(np.float32))
        (d / "chunks.json").write_text(
            json.dumps([c.to_dict() for c in chunks], ensure_ascii=False), encoding="utf-8"
        )
        (d / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
        return d

    def __len__(self) -> int:
        return len(self.chunks)

    def search(
        self,
        query_vec: np.ndarray,
        *,
        profile_id: str | None = None,
        top_k: int = 4,
        min_score: float = 0.0,
        topic_ids: set[str] | None = None,
        query_text: str | None = None,
        textbook_id: str | None = None,
    ) -> list[Hit]:
        """textbook_id 非空时：别的教材（textbook_id 不同）的教材块不参与检索，本教材的块乘 OWN_TEXTBOOK_WEIGHT；
        没有 textbook_id 的块（讲义、sources.yaml 的教材 / 课件 / 源代码）照常参与。"""
        if len(self.chunks) == 0:
            return []
        mask = np.ones(len(self.chunks), dtype=bool)
        if profile_id is not None:
            mask &= np.array([c.profile in (None, profile_id) for c in self.chunks])
        if topic_ids is not None:
            mask &= np.array([c.topic_id in topic_ids for c in self.chunks])
        if textbook_id is not None:
            mask &= np.array([getattr(c, "textbook_id", None) in (None, textbook_id) for c in self.chunks])
        scores = self.vectors @ query_vec.astype(np.float32)
        scores = np.where(mask, scores, -1.0)
        qterms = lexical_terms(query_text) if query_text else set()
        cand = np.argsort(-scores)[: (len(self.chunks) if qterms else max(top_k * 3, top_k))]
        rescored = [
            (
                (float(scores[i]) + lexical_bonus(qterms, self.chunks[i])) * KIND_WEIGHT.get(self.chunks[i].kind, 1.0)
                * (OWN_TEXTBOOK_WEIGHT if textbook_id and getattr(self.chunks[i], "textbook_id", None) == textbook_id else 1.0),
                i,
            )
            for i in cand
            if scores[i] > -1.0
        ]
        rescored.sort(key=lambda t: -t[0])
        hits: list[Hit] = []
        seen: set[tuple[str, str, int | None]] = set()
        for sc, i in rescored:
            if sc < min_score:
                break
            c = self.chunks[i]
            key = (c.source, c.heading, c.page)
            if key in seen:
                continue
            seen.add(key)
            hits.append(Hit(c, sc))
            if len(hits) >= top_k:
                break
        return hits
