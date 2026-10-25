"""老师临时给的课件（PPTX）快速入库：逐页抽文字 → 按页切块（kind=slides）→ 增量写进现有索引（课堂版方案 §G）。

用法（在 backend/ 目录下）：
  python -m scripts.ingest_slides --pptx <路径> --title "本次课课件" --chapter 5 --dry-run   # 只打印每页字数与挂到的知识点
  python -m scripts.ingest_slides --pptx <路径> --title "本次课课件" --chapter 5             # 向量化并写进 data/index/<pack>/
  python -m scripts.ingest_slides ... --force                                               # 这份课件的块全部重新向量化

- 每页一块（超长再按段落切），正文 = 标题 + 文本框 / 表格 / 分组里的文字 + 讲者备注（与 sources.yaml 的课件入库同一套抽取）。
- 块 id = `slides:<title>:<页>`（一页切成多块时第 2 块起加 `:<序号>`）；来源标题 = --title，页码 = 幻灯片序号，
  检索出处显示为"本次课课件 · 第 12 页"。
- 增量：索引里其它块原样保留；同一个 --title 的旧块整体换成这次的（页删了就没了）；同 id 同文本复用旧向量，不重算 embedding。
- 知识点：有 --chapter 时默认挂章级（如 ch5），再尽量挂到节：
    ① 与参考课件某页几乎一样（Jaccard ≥ 0.6）→ 那页的节；
    ② 页首两行里行首的小节号（如 "5.5.1 遍历二叉树"）唯一对应 syllabus 某节 book.sections → 该节；
    ③ 与 sources.yaml 同章课件（slides[].topics 页区间，或 syllabus 的 ppt.slides）逐页比文本相似度（2-gram Jaccard），
       足够像（≥ 0.3）且最像的几页指向同一节 → 该节；
    ④ 前后最近的已挂节的页（相隔 ≤3 页）是同一节 → 跟着挂；
    ⑤ 都不行 → 章级。没给 --chapter 时不挂知识点（topic 为空，只参与全库检索）。
- 注意：之后跑 `python -m scripts.ingest`（全量 / 增量重建）会按课程包重写索引，这里加的块会丢，需要再跑一次本脚本；
  后端进程缓存了索引，写完要重启后端（老师机器：Restart-Service WickMindBackend -Force）才能检索到。
"""

from __future__ import annotations

import argparse
import hashlib
import logging
import re
import sys
import time
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from app.config import ROOT, get_settings
from app.packs.loader import Pack, get_active_pack, load_pack
from app.rag.chunker import Chunk, _pptx_slide_text, _split_long
from app.rag.embeddings import embed_texts
from app.rag.index import VectorIndex, index_dir, lexical_terms
from app.rag.ingest import embed_text_of
from app.rag.sources import SyllabusIndex, _in_ranges, _ranges, load_sources_config, load_syllabus_index

log = logging.getLogger("wickmind.ingest")

MAX_CHARS = 900          # 与 sources.yaml 课件的默认切块长度一致
MATCH_MIN = 0.30         # 文本相似度门槛（Jaccard）
MATCH_MIN_TERMS = 4      # 少于这么多个 2-gram 的页（"思考""练习"）不做相似度匹配
SMOOTH_GAP = 3           # 平滑：前后最近的已挂节页相隔不超过这么多页
# 小节号只认行首的（"5.5.1 遍历二叉树"），不认"算法 5.2""练习题 5.3""图 5.1"里的编号
_SECNO = re.compile(r"^\s*(\d{1,2})\.(\d{1,2})(?:\.(\d{1,2}))?(?![\d.])", re.M)
STRONG_MATCH = 0.60     # 文本几乎一样：优先于小节号


# ---------------------------------------------------------------- 读课件
@dataclass
class SlidePage:
    page: int
    text: str

    @property
    def head(self) -> str:
        """页首一行（预览用）。"""
        return next((ln.strip() for ln in self.text.splitlines() if ln.strip()), "")


def slide_pages(pptx: Path, mark_scripts: bool = True) -> list[SlidePage]:
    """每张幻灯片一项（含空页，text 为空），page = 幻灯片序号（1 起）。"""
    from pptx import Presentation

    prs = Presentation(str(pptx))
    return [SlidePage(i, _pptx_slide_text(s, mark_scripts=mark_scripts)) for i, s in enumerate(prs.slides, start=1)]


def parse_pages(spec: str | None, n: int) -> tuple[int, int]:
    """"2-29" → (2, 29)；"5" → (5, 5)；空 → (1, n)。越界截到 [1, n]。"""
    if not spec:
        return 1, n
    m = re.fullmatch(r"\s*(\d+)\s*(?:[-~～]\s*(\d+))?\s*", spec)
    if not m:
        raise SystemExit(f"--pages 的格式是 起-止，如 2-29（收到 {spec!r}）")
    a = int(m.group(1))
    b = int(m.group(2) or a)
    a, b = max(1, min(a, b)), min(n, max(a, b))
    if a > b:
        raise SystemExit(f"--pages {spec} 超出课件页数（共 {n} 页）")
    return a, b


# ---------------------------------------------------------------- 知识点映射
@dataclass
class RefSlide:
    """参考课件（sources.yaml 同章）的一页：文本的 2-gram 与它挂的知识点。"""
    source: str
    page: int
    topic: str
    terms: set[str] = field(default_factory=set)


@dataclass
class PageTopic:
    page: int
    topic: str
    method: str          # section / match / smooth / chapter / none
    score: float = 0.0
    ref: str = ""        # 匹配到的参考页（"第5章课件 p40"）


def _jaccard(a: set[str], b: set[str]) -> float:
    return len(a & b) / len(a | b) if a and b else 0.0


def load_reference_slides(pack_dir: Path, chapter: int, idx: SyllabusIndex, root: Path = ROOT) -> list[RefSlide]:
    """sources.yaml 里 chapter 与之相同的课件，逐页读文本并按页区间挂知识点（与 rag/sources.slides_chunks 同一规则）。"""
    cfg = load_sources_config(pack_dir) or {}
    out: list[RefSlide] = []
    for s in cfg.get("slides") or []:
        if s.get("chapter") is None or int(s["chapter"]) != chapter:
            continue
        path = root / s["path"]
        if not path.exists():
            log.warning("参考课件不存在，跳过：%s", s["path"])
            continue
        if s.get("topics") is not None:
            ranges = {tid: _ranges(r) for tid, r in (s.get("topics") or {}).items()}
        else:
            ranges = idx.slide_topics(path.name)
        default = idx.chapter_id(chapter)
        name = str(s.get("title") or path.stem)
        for p in slide_pages(path, mark_scripts=bool(s.get("mark_scripts", False))):
            if not p.text:
                continue
            topic = next((tid for tid, rs in ranges.items() if _in_ranges(p.page, rs)), default)
            out.append(RefSlide(name, p.page, topic, lexical_terms(p.text)))
    return out


def _section_topic(text: str, chapter: int, idx: SyllabusIndex) -> str | None:
    """页首两行的小节号 → 唯一对应的节（"5.5.1" 精确命中 book.sections，"5.4" 只有一节以它开头时才算）。"""
    head = "\n".join([ln for ln in text.splitlines() if ln.strip()][:2])
    for m in _SECNO.finditer(head):
        if int(m.group(1)) != chapter:
            continue
        sec = ".".join(g for g in m.groups() if g)
        exact = {t.id for t in idx.topics if t.chapter == chapter and sec in t.sections}
        if len(exact) == 1:
            return exact.pop()
        under = {t.id for t in idx.topics if t.chapter == chapter
                 and any(s == sec or s.startswith(sec + ".") for s in t.sections)}
        if len(under) == 1:
            return under.pop()
    return None


def map_topics(pages: list[SlidePage], chapter: int | None, idx: SyllabusIndex, refs: list[RefSlide]) -> list[PageTopic]:
    """逐页决定知识点（规则见模块说明）。没给 chapter → topic 全为空（method none）。"""
    if chapter is None:
        return [PageTopic(p.page, "", "none") for p in pages]
    chapter_id = idx.chapter_id(chapter)
    out: list[PageTopic] = []
    for p in pages:
        terms = lexical_terms(p.text)
        best: list[tuple[float, RefSlide]] = []
        if len(terms) >= MATCH_MIN_TERMS and refs:
            scored = sorted(((_jaccard(terms, r.terms), r) for r in refs), key=lambda t: -t[0])
            top = scored[0][0]
            # 最像的那几页（与最高分差 0.02 以内）都指向同一节才算数，避免两节里的同一张"练习"页误挂
            best = [t for t in scored if t[0] >= max(MATCH_MIN, top - 0.02)]
        topics = {r.topic for _, r in best}
        sec = _section_topic(p.text, chapter, idx)
        if sec and not (best and len(topics) == 1 and best[0][0] >= STRONG_MATCH):
            out.append(PageTopic(p.page, sec, "section", 1.0))
        elif best and len(topics) == 1:
            sc, r = best[0]
            out.append(PageTopic(p.page, r.topic, "match" if r.topic != chapter_id else "chapter", round(sc, 3), f"{r.source} p{r.page}"))
        else:
            out.append(PageTopic(p.page, chapter_id, "chapter"))
    # 平滑：没挂上节的页，前后最近的挂了节的页（各自相隔 ≤ SMOOTH_GAP）是同一节就跟着挂
    anchored = [i for i, t in enumerate(out) if t.method in ("section", "match")]
    for i, t in enumerate(out):
        if t.method != "chapter" or t.ref:
            continue
        prev = next((j for j in reversed(anchored) if j < i), None)
        nxt = next((j for j in anchored if j > i), None)
        if prev is None or nxt is None:
            continue
        if out[prev].topic == out[nxt].topic and pages[i].page - pages[prev].page <= SMOOTH_GAP \
                and pages[nxt].page - pages[i].page <= SMOOTH_GAP:
            out[i] = PageTopic(t.page, out[prev].topic, "smooth")
    return out


def page_topics_for(pack: Pack, pages: list[SlidePage], chapter: int | None, root: Path = ROOT) -> list[PageTopic]:
    """读 syllabus + sources.yaml 的参考课件后映射（live_drafts 也用它）。"""
    if chapter is None:
        return map_topics(pages, None, SyllabusIndex(), [])
    idx = load_syllabus_index(pack.dir)
    refs = load_reference_slides(pack.dir, chapter, idx, root=root)
    return map_topics(pages, chapter, idx, refs)


# ---------------------------------------------------------------- 切块
def chunk_id(title: str, page: int, piece: int = 0) -> str:
    return f"slides:{title}:{page}" + (f":{piece}" if piece else "")


def id_prefix(title: str) -> str:
    return f"slides:{title}:"


def build_chunks(pptx: Path, title: str, pages: list[SlidePage], topics: list[PageTopic]) -> list[Chunk]:
    by_page = {t.page: t for t in topics}
    chunks: list[Chunk] = []
    for p in pages:
        if not p.text:
            continue
        t = by_page.get(p.page)
        for j, piece in enumerate(_split_long(p.text, MAX_CHARS)):
            chunks.append(Chunk(
                id=chunk_id(title, p.page, j),
                source=pptx.name,
                topic_id=t.topic if t else "",
                title=title,
                heading=f"第 {p.page} 页",
                text=piece,
                page=p.page,
                extra={"adhoc_slides": title, "match": t.method if t else "none"},
                kind="slides",
            ))
    return chunks


# ---------------------------------------------------------------- 写索引（增量）
@dataclass
class WriteStats:
    total: int
    kept: int          # 索引里其它来源的块
    replaced: int      # 同标题旧块（被这次替换）
    reused: int        # 新块里复用旧向量的
    embedded: int      # 新块里重新向量化的


def write_index(pack_id: str, title: str, chunks: list[Chunk], *, embed: Callable = embed_texts,
                force: bool = False, file_info: dict | None = None) -> WriteStats:
    """把 chunks 增量写进 data/index/<pack>/：其它块与向量原样保留，同 --title 的旧块整体替换。"""
    model = get_settings().models.embedding
    old = VectorIndex.load(pack_id)
    if old is not None and old.manifest.get("model") not in (None, model):
        raise SystemExit(f"现有索引的 embedding 模型是 {old.manifest.get('model')}，与当前配置 {model} 不同；先跑 python -m scripts.ingest --force")
    prefix = id_prefix(title)
    kept_c: list[Chunk] = []
    kept_v: list[np.ndarray] = []
    prev: dict[str, tuple[str, np.ndarray]] = {}
    if old is not None:
        for c, v in zip(old.chunks, old.vectors):
            if c.id.startswith(prefix):
                prev[c.id] = (embed_text_of(c), v)
            else:
                kept_c.append(c)
                kept_v.append(v)
    vectors: list[np.ndarray | None] = []
    reused = 0
    for c in chunks:
        hit = None if force else prev.get(c.id)
        if hit is not None and hit[0] == embed_text_of(c):
            vectors.append(hit[1])
            reused += 1
        else:
            vectors.append(None)
    todo = [i for i, v in enumerate(vectors) if v is None]
    if todo:
        new = embed([embed_text_of(chunks[i]) for i in todo])
        for i, v in zip(todo, new):
            vectors[i] = np.asarray(v, dtype=np.float32)
    all_v = kept_v + [v for v in vectors if v is not None]
    if all_v:
        dims = {len(v) for v in all_v}
        if len(dims) != 1:
            raise SystemExit(f"向量维度不一致：{sorted(dims)}（索引是旧模型建的？先跑 python -m scripts.ingest --force）")
        matrix = np.vstack(all_v).astype(np.float32)
    else:
        matrix = np.zeros((0, 0), dtype=np.float32)
    all_c = kept_c + chunks
    manifest = dict(old.manifest) if old is not None else {"pack": pack_id, "model": model, "files": {}}
    manifest["model"] = model
    manifest["dim"] = int(matrix.shape[1]) if matrix.size else manifest.get("dim", 0)
    manifest["chunks"] = len(all_c)
    manifest["kinds"] = dict(Counter(c.kind for c in all_c))
    adhoc = dict(manifest.get("adhoc_slides") or {})
    adhoc[title] = {**(file_info or {}), "chunks": len(chunks), "at": time.strftime("%Y-%m-%d %H:%M:%S")}
    manifest["adhoc_slides"] = adhoc
    VectorIndex.save(pack_id, matrix, all_c, manifest)
    return WriteStats(len(all_c), len(kept_c), len(prev), reused, len(todo))


# ---------------------------------------------------------------- 入口
def _print_plan(pages: list[SlidePage], topics: list[PageTopic], chunks: list[Chunk], title: str) -> None:
    by_page = {t.page: t for t in topics}
    pieces = Counter(c.page for c in chunks)
    for p in pages:
        t = by_page[p.page]
        if not p.text:
            print(f"  第 {p.page:>3} 页     0 字  （空页，跳过）")
            continue
        tag = {"section": "小节号", "match": f"像 {t.ref} {t.score:.2f}", "smooth": "随前后页",
               "chapter": "章级" + (f"（像 {t.ref} {t.score:.2f}）" if t.ref else ""), "none": "不挂"}[t.method]
        more = f" ×{pieces[p.page]} 块" if pieces[p.page] > 1 else ""
        print(f"  第 {p.page:>3} 页 {len(p.text):>5} 字  {t.topic or '-':<22} {tag}{more}  | {p.head[:30]}")
    by_topic = Counter(c.topic_id or "-" for c in chunks)
    by_method = Counter(by_page[p.page].method for p in pages if p.text)
    print(f"共 {len(pages)} 页，{len(chunks)} 块（来源标题「{title}」，出处形如「{title} · 第 {chunks[0].page if chunks else 1} 页」）")
    print("按知识点：" + "，".join(f"{k} {v}" for k, v in sorted(by_topic.items())))
    print("按挂法：" + "，".join(f"{k} {v}" for k, v in sorted(by_method.items())))


def run(argv: list[str] | None = None, *, embed: Callable = embed_texts, root: Path = ROOT) -> dict:
    ap = argparse.ArgumentParser(prog="python -m scripts.ingest_slides", description="老师课件（PPTX）快速增量入库")
    ap.add_argument("--pptx", required=True, help="课件路径")
    ap.add_argument("--title", required=True, help="来源标题（检索出处显示为「标题 · 第 n 页」），同标题再跑会整体替换")
    ap.add_argument("--chapter", type=int, default=None, help="章号：页挂章级，并按 sources.yaml 同章课件尽量挂到节")
    ap.add_argument("--pack", default=None, help="课程包 id，默认 settings.toml 的 active_pack")
    ap.add_argument("--force", action="store_true", help="这份课件的块全部重新向量化")
    ap.add_argument("--dry-run", action="store_true", help="只打印每页字数与挂到的知识点，不调 embedding、不写索引")
    args = ap.parse_args(argv)

    pptx = Path(args.pptx)
    if not pptx.exists():
        raise SystemExit(f"找不到课件：{pptx}")
    title = args.title.strip()
    if not title:
        raise SystemExit("--title 不能为空")
    pack = load_pack(args.pack) if args.pack else get_active_pack()
    pages = slide_pages(pptx)
    topics = page_topics_for(pack, pages, args.chapter, root=root)
    chunks = build_chunks(pptx, title, pages, topics)
    print(f"{pack.id}: {pptx.name}" + ("（dry-run，不调 embedding、不写索引）" if args.dry_run else ""))
    _print_plan(pages, topics, chunks, title)
    result = {"pack": pack.id, "pages": pages, "topics": topics, "chunks": chunks, "stats": None}
    if args.dry_run:
        return result
    info = {"file": pptx.name, "sha1": hashlib.sha1(pptx.read_bytes()).hexdigest(), "chapter": args.chapter}
    st = write_index(pack.id, title, chunks, embed=embed, force=args.force, file_info=info)
    print(f"写入 {index_dir(pack.id)}：索引共 {st.total} 块（其它来源 {st.kept}，替换同标题旧块 {st.replaced}；"
          f"本课件复用向量 {st.reused}、新向量化 {st.embedded}）")
    print("提示：后端进程缓存了索引，重启后端后才检索得到（老师机器：Restart-Service WickMindBackend -Force）。")
    result["stats"] = st
    return result


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
    logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(name)s: %(message)s")
    run()


if __name__ == "__main__":
    main()
