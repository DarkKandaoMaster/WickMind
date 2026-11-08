"""把课程包 docs/ 与 sources.yaml 里的外部资料切块、向量化、写索引。

顺序：先切 docs/ 下的自写讲义（md，kind=notes；以前的 pdf/pptx 也照旧），再追加 sources.yaml 的教材 / 课件 / 源代码块。
增量：块 id 相同且送去向量化的文本完全一致就复用旧向量（换了切块规则也不会用到过期向量）。
教材 PDF（packs/<pack>/textbooks/<id>.yaml 的 pdf，见 rag/textbooks.py）：textbooks 参数指定入哪几本；
不传 = 沿用上次索引 manifest 里记的那几本（免得一次不带 --textbooks 的重建把教材块丢掉）。
"""

from __future__ import annotations

import hashlib
import logging
import time
from pathlib import Path

import numpy as np

from ..config import ROOT, get_settings
from ..packs.loader import Pack
from .chunker import Chunk, chunk_file, iter_doc_files
from .embeddings import embed_texts
from .index import VectorIndex, index_dir
from .sources import build_source_chunks
from .textbooks import resolve_textbooks, textbook_chunks

log = logging.getLogger("wickmind.ingest")


def _file_hash(p: Path) -> str:
    return hashlib.sha1(p.read_bytes()).hexdigest()


def embed_text_of(c: Chunk) -> str:
    """送去向量化的文本：标题｜小节 + 正文。"""
    return f"{c.title}｜{c.heading}\n{c.text}"


def previous_textbooks(pack: Pack) -> list[str]:
    """上次索引 manifest 里记的教材 id（没有索引 / 没记为空）。"""
    import json

    p = index_dir(pack.id) / "manifest.json"
    if not p.is_file():
        return []
    try:
        return [t for t in json.loads(p.read_text(encoding="utf-8")).get("textbooks") or [] if pack.textbook(t)]
    except (ValueError, OSError):
        return []


def collect_chunks(
    pack: Pack,
    *,
    chapters: list[int] | None = None,
    root: Path = ROOT,
    textbooks: list[str] | str | None = None,
    extract=None,
) -> tuple[list[Chunk], dict[str, str]]:
    """切块但不向量化：返回 (块列表, {文件: sha1})。docs/ 下的文件键是相对 docs/ 的路径，外部资料是相对仓库根的路径。
    textbooks = 要入库的教材 id 列表（或 "all" / 逗号分隔串）；extract 可注入（测试用，替换 pdftotext）。"""
    docs_dir = pack.dir / "docs"
    files = iter_doc_files(docs_dir) if docs_dir.exists() else []
    all_chunks: list[Chunk] = []
    hashes: dict[str, str] = {}
    for f in files:
        rel = f.relative_to(docs_dir).as_posix()
        hashes[rel] = _file_hash(f)
        try:
            chunks = chunk_file(f, docs_dir)
        except Exception as e:
            log.warning("解析失败，已跳过：%s（%s）", rel, e)
            continue
        if not chunks:
            log.warning("跳过（不支持或为空）：%s", rel)
            continue
        all_chunks.extend(chunks)
    src_chunks, src_hashes = build_source_chunks(pack.dir, chapters=chapters, root=root)
    all_chunks.extend(src_chunks)
    hashes.update(src_hashes)
    for tb in resolve_textbooks(pack, textbooks):
        kw = {"extract": extract} if extract is not None else {}
        try:
            tb_chunks, tb_hashes = textbook_chunks(pack, tb, root=root, **kw)
        except Exception as e:  # noqa: BLE001 —— 一本教材抽不出来不影响别的
            log.warning("教材 %s 入库失败，已跳过：%s: %s", tb.id, type(e).__name__, e)
            continue
        all_chunks.extend(tb_chunks)
        hashes.update(tb_hashes)
    return all_chunks, hashes


def build_index(
    pack: Pack,
    *,
    force: bool = False,
    embed=embed_texts,
    chapters: list[int] | None = None,
    root: Path = ROOT,
    textbooks: list[str] | str | None = None,
) -> VectorIndex:
    """返回构建好的索引；embed 可注入（测试用）。chapters 覆盖 sources.yaml 的 chapters。
    textbooks 为 None = 沿用上次索引里的教材（previous_textbooks）。"""
    settings = get_settings()
    model = settings.models.embedding

    old = None if force else VectorIndex.load(pack.id)
    old_vec: dict[str, tuple[str, np.ndarray]] = {}
    if old and old.manifest.get("model") == model:
        for c, v in zip(old.chunks, old.vectors):
            old_vec[c.id] = (embed_text_of(c), v)

    tb_ids = [tb.id for tb in resolve_textbooks(pack, textbooks)] if textbooks is not None else previous_textbooks(pack)
    all_chunks, hashes = collect_chunks(pack, chapters=chapters, root=root, textbooks=tb_ids)

    vectors: list[np.ndarray | None] = []
    reused = 0
    for c in all_chunks:
        prev = old_vec.get(c.id)
        if prev is not None and prev[0] == embed_text_of(c):
            vectors.append(prev[1])
            reused += 1
        else:
            vectors.append(None)

    todo = [i for i, v in enumerate(vectors) if v is None]
    t0 = time.time()
    if todo:
        new_vecs = embed([embed_text_of(all_chunks[i]) for i in todo])
        for i, v in zip(todo, new_vecs):
            vectors[i] = v
    dim = len(vectors[0]) if vectors else 0
    matrix = np.vstack(vectors).astype(np.float32) if vectors else np.zeros((0, dim), dtype=np.float32)
    kinds: dict[str, int] = {}
    for c in all_chunks:
        kinds[c.kind] = kinds.get(c.kind, 0) + 1
    manifest = {
        "pack": pack.id,
        "model": model,
        "dim": int(matrix.shape[1]) if matrix.size else dim,
        "chunks": len(all_chunks),
        "kinds": kinds,
        "chapters": chapters,
        "textbooks": tb_ids,
        "files": hashes,
        "built_at": time.strftime("%Y-%m-%d %H:%M:%S"),
    }
    VectorIndex.save(pack.id, matrix, all_chunks, manifest)
    log.info(
        "索引完成：%d 个文件，%d 块（复用 %d，新向量化 %d，%.1fs）",
        len(hashes), len(all_chunks), reused, len(todo), time.time() - t0,
    )
    return VectorIndex(matrix, all_chunks, manifest)
