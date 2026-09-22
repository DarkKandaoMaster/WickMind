"""把课程包 docs/ 切块、向量化、写索引。增量：文件哈希没变就复用旧向量。"""

from __future__ import annotations

import hashlib
import logging
import time
from pathlib import Path

import numpy as np

from ..config import get_settings
from ..packs.loader import Pack
from .chunker import Chunk, chunk_file, iter_doc_files
from .embeddings import embed_texts
from .index import VectorIndex

log = logging.getLogger("wickmind.ingest")


def _file_hash(p: Path) -> str:
    return hashlib.sha1(p.read_bytes()).hexdigest()


def build_index(pack: Pack, *, force: bool = False, embed=embed_texts) -> VectorIndex:
    """返回构建好的索引；embed 可注入（测试用）。"""
    settings = get_settings()
    docs_dir = pack.dir / "docs"
    files = iter_doc_files(docs_dir)
    model = settings.models.embedding

    old = None if force else VectorIndex.load(pack.id)
    old_hashes: dict[str, str] = (old.manifest.get("files") or {}) if old and old.manifest.get("model") == model else {}
    old_vec_by_id: dict[str, np.ndarray] = {}
    if old and old_hashes:
        for c, v in zip(old.chunks, old.vectors):
            old_vec_by_id[c.id] = v

    all_chunks: list[Chunk] = []
    vectors: list[np.ndarray | None] = []
    new_hashes: dict[str, str] = {}
    reused = 0
    for f in files:
        rel = f.relative_to(docs_dir).as_posix()
        h = _file_hash(f)
        new_hashes[rel] = h
        try:
            chunks = chunk_file(f, docs_dir)
        except Exception as e:
            log.warning("解析失败，已跳过：%s（%s）", rel, e)
            continue
        if not chunks:
            log.warning("跳过（不支持或为空）：%s", rel)
            continue
        unchanged = old_hashes.get(rel) == h
        for c in chunks:
            all_chunks.append(c)
            if unchanged and c.id in old_vec_by_id:
                vectors.append(old_vec_by_id[c.id])
                reused += 1
            else:
                vectors.append(None)

    todo = [i for i, v in enumerate(vectors) if v is None]
    t0 = time.time()
    if todo:
        texts = [f"{all_chunks[i].title}｜{all_chunks[i].heading}\n{all_chunks[i].text}" for i in todo]
        new_vecs = embed(texts)
        for i, v in zip(todo, new_vecs):
            vectors[i] = v
    dim = len(vectors[0]) if vectors else 0
    matrix = np.vstack(vectors).astype(np.float32) if vectors else np.zeros((0, dim), dtype=np.float32)
    manifest = {
        "pack": pack.id,
        "model": model,
        "dim": int(matrix.shape[1]) if matrix.size else dim,
        "chunks": len(all_chunks),
        "files": new_hashes,
        "built_at": time.strftime("%Y-%m-%d %H:%M:%S"),
    }
    VectorIndex.save(pack.id, matrix, all_chunks, manifest)
    log.info(
        "索引完成：%d 个文件，%d 块（复用 %d，新向量化 %d，%.1fs）",
        len(files), len(all_chunks), reused, len(todo), time.time() - t0,
    )
    return VectorIndex(matrix, all_chunks, manifest)
