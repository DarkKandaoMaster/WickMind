"""向量索引：data/index/<pack-id>/ 下的 vectors.npy + chunks.json + manifest.json。

进程内加载一次；余弦检索 = 归一化向量的点积。
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from ..config import DATA_DIR
from .chunker import Chunk


def index_dir(pack_id: str) -> Path:
    return DATA_DIR / "index" / pack_id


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
        chunks = [Chunk(**c) for c in json.loads((d / "chunks.json").read_text(encoding="utf-8"))]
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
    ) -> list[Hit]:
        if len(self.chunks) == 0:
            return []
        mask = np.ones(len(self.chunks), dtype=bool)
        if profile_id is not None:
            mask &= np.array([c.profile in (None, profile_id) for c in self.chunks])
        if topic_ids is not None:
            mask &= np.array([c.topic_id in topic_ids for c in self.chunks])
        scores = self.vectors @ query_vec.astype(np.float32)
        scores = np.where(mask, scores, -1.0)
        order = np.argsort(-scores)[: max(top_k * 3, top_k)]
        hits: list[Hit] = []
        seen: set[tuple[str, str]] = set()
        for i in order:
            sc = float(scores[i])
            if sc < min_score:
                break
            c = self.chunks[i]
            key = (c.source, c.heading)
            if key in seen:
                continue
            seen.add(key)
            hits.append(Hit(c, sc))
            if len(hits) >= top_k:
                break
        return hits
