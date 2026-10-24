"""按课程包的 sources.yaml 把外部资料切块：教材 PDF、老师 PPT、教材算法源代码、LeetCode 练习题源代码。

规则见方案 §4.3（切块规则 1～3）：
- 教材：只读 chapters 内的页；删页眉页脚 / 页边注；书签切小节；同一小节内按段落拼到 ≤900 字；
  title = "教材 5.5.1 遍历二叉树"，heading = 小节 + 页内三级标题，page = 印刷页，kind = textbook；
  topic 由 syllabus 的 book.sections / pages / algorithms 推算（TextbookTopics）。
- PPT：每页一块，页码 = 幻灯片序号，topic 按 sources.yaml 的页区间，title = "第5章课件"，kind = slides。
- 源代码：GBK → UTF-8，一份文件一块（超 max_chars 按空行分隔的函数块切），title = "算法 5.3 …"，
  heading = "源代码"，topic 按算法号，kind = code；LeetCode 练习题同理。

syllabus 直接读 yaml（不经 loader 的 pydantic 模型），只用到 chapter.id / number 与 topic.id / book。
所有路径相对仓库根（config.ROOT）；引用的文件找不到就警告跳过。
"""

from __future__ import annotations

import hashlib
import logging
import re
from dataclasses import dataclass, field
from pathlib import Path

import yaml

from ..config import ROOT
from .chunker import (
    EXERCISE_PREFIX,
    Chunk,
    OutlineSection,
    _chunk_id,
    _split_long,
    chapter_page_ranges,
    chunk_pdf_pages,
    chunk_pptx,
    pdf_page_text,
    read_pdf_outline,
)

log = logging.getLogger("wickmind.ingest")


# ---------------------------------------------------------------- syllabus

@dataclass
class TopicBook:
    id: str
    chapter: int | None
    sections: list[str] = field(default_factory=list)
    pages: tuple[int, int] | None = None
    algorithms: list[str] = field(default_factory=list)
    order: int = 0
    ppt_file: str = ""                                          # syllabus 的 ppt.file（文件名）
    ppt_slides: list[tuple[int, int]] = field(default_factory=list)

    @property
    def width(self) -> int:
        return self.pages[1] - self.pages[0] if self.pages else 10**6

    def covers(self, page: int) -> bool:
        return bool(self.pages) and self.pages[0] <= page <= self.pages[1]


@dataclass
class SyllabusIndex:
    topics: list[TopicBook] = field(default_factory=list)
    chapter_ids: dict[int, str] = field(default_factory=dict)

    def chapter_id(self, n: int | None) -> str:
        if n is None:
            return ""
        return self.chapter_ids.get(n, f"ch{n}")

    def by_algorithm(self, algo: str) -> str | None:
        for t in self.topics:
            if algo in t.algorithms:
                return t.id
        return None

    def slide_topics(self, ppt_name: str) -> dict[str, list[tuple[int, int]]]:
        """syllabus 里 ppt.file 是这份课件（按文件名比）的知识点 → 幻灯片页区间。"""
        return {t.id: t.ppt_slides for t in self.topics if t.ppt_file and t.ppt_slides and Path(t.ppt_file).name == ppt_name}

    @classmethod
    def from_chapters(cls, chapters: list[dict]) -> "SyllabusIndex":
        idx = cls()
        order = 0
        for i, ch in enumerate(chapters or [], start=1):
            num = ch.get("number")
            if num is None:
                m = re.search(r"(\d+)$", str(ch.get("id", "")))
                num = int(m.group(1)) if m else i
            num = int(num)
            idx.chapter_ids[num] = str(ch.get("id") or f"ch{num}")
            for t in ch.get("topics") or []:
                book = t.get("book") or {}
                pages = book.get("pages")
                ppt = t.get("ppt") or {}
                idx.topics.append(TopicBook(
                    id=str(t["id"]),
                    chapter=num,
                    sections=[str(s) for s in book.get("sections") or []],
                    pages=(int(pages[0]), int(pages[1])) if pages and len(pages) == 2 else None,
                    algorithms=[str(a) for a in book.get("algorithms") or []],
                    order=order,
                    ppt_file=str(ppt.get("file") or ""),
                    ppt_slides=_ranges(ppt.get("slides")),
                ))
                order += 1
        return idx


def load_syllabus_index(pack_dir: Path) -> SyllabusIndex:
    p = pack_dir / "syllabus.yaml"
    if not p.exists():
        return SyllabusIndex()
    raw = yaml.safe_load(p.read_text(encoding="utf-8")) or []
    if isinstance(raw, dict):
        raw = raw.get("chapters") or []
    return SyllabusIndex.from_chapters(raw)


# ---------------------------------------------------------------- 页区间

def _ranges(v) -> list[tuple[int, int]]:
    """[a, b] 或 [[a, b], [c, d]] → [(a, b), (c, d)]。"""
    if not v:
        return []
    if isinstance(v[0], (list, tuple)):
        return [(int(a), int(b)) for a, b in v]
    return [(int(v[0]), int(v[1]))]


def _in_ranges(n: int, ranges: list[tuple[int, int]]) -> bool:
    return any(a <= n <= b for a, b in ranges)


def _sec_under(child: str, parent: str) -> bool:
    return child == parent or child.startswith(parent + ".")


# ---------------------------------------------------------------- 教材知识点映射

class TextbookTopics:
    """(小节, 页内三级标题, 印刷页, 算法号集合) → topic_id。

    1. 候选 = book.sections 里有本小节或其上级节的知识点；有 subsection_topics 规则时按三级标题序号缩小候选；
       块里出现的算法号命中某些候选的 book.algorithms 就只留它们；再留 book.pages 覆盖本页的；取页码区间最窄的。
    2. 没有候选：section_topics 按页指定 → 本节的下属小节里页码覆盖本页的知识点（如 5.5 的导语）→ 章级。
    0. 最先：段落属于某道"算法练习题 x.y"（算法号集合里的 "练习题x.y"）且 exercise_topics 有它，直接用。
    """

    def __init__(
        self,
        idx: SyllabusIndex,
        section_topics: dict | None = None,
        subsection_topics: dict | None = None,
        exercise_topics: dict | None = None,
    ):
        self.idx = idx
        self.exercise_topics = {str(k): str(v) for k, v in (exercise_topics or {}).items()}
        self.section_topics = {str(k): {t: _ranges(r) for t, r in (v or {}).items()} for k, v in (section_topics or {}).items()}
        self.subsection_topics = {
            str(k): {str(n): list(ts) for n, ts in (v or {}).items()} for k, v in (subsection_topics or {}).items()
        }

    @staticmethod
    def _pick(cands: list[TopicBook], page: int, algos: set[str]) -> str:
        if algos:
            hit = [t for t in cands if set(t.algorithms) & algos]
            if hit:
                cands = hit
        covering = [t for t in cands if t.covers(page)]
        if covering:
            return min(covering, key=lambda t: (t.width, t.order)).id

        def dist(t: TopicBook) -> int:
            if not t.pages:
                return 10**6
            return min(abs(page - t.pages[0]), abs(page - t.pages[1]))

        return min(cands, key=lambda t: (dist(t), t.width, t.order)).id

    def __call__(self, section: OutlineSection | None, sub: str | None, page: int, algos: set[str]) -> str:
        chapter = section.chapter if section else None
        default = self.idx.chapter_id(chapter)
        for a in sorted(algos):
            if a.startswith(EXERCISE_PREFIX) and a[len(EXERCISE_PREFIX):] in self.exercise_topics:
                return self.exercise_topics[a[len(EXERCISE_PREFIX):]]
        algos = {a for a in algos if not a.startswith(EXERCISE_PREFIX)}
        if section is None or not section.number:
            return default
        num = section.number
        topics = [t for t in self.idx.topics if t.chapter in (chapter, None)]
        cands = [t for t in topics if any(_sec_under(num, s) for s in t.sections)]
        if cands:
            rule = self.subsection_topics.get(num)
            if rule and sub:
                m = re.match(r"\s*(\d+)", sub)
                if m and m.group(1) in rule:
                    narrowed = [t for t in cands if t.id in rule[m.group(1)]]
                    if narrowed:
                        cands = narrowed
            return self._pick(cands, page, algos)
        for tid, rs in (self.section_topics.get(num) or {}).items():
            if _in_ranges(page, rs):
                return tid
        below = [t for t in topics if any(s.startswith(num + ".") for s in t.sections) and t.covers(page)]
        if below:
            return self._pick(below, page, algos)
        return default


# ---------------------------------------------------------------- 各来源

def _rel(p: Path, root: Path) -> str:
    try:
        return p.relative_to(root).as_posix()
    except ValueError:
        return p.as_posix()


def _file_hash(p: Path) -> str:
    h = hashlib.sha1()
    with p.open("rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def read_source_code(path: Path, encoding: str = "gbk") -> str:
    """源代码文件 → 文本：先按 UTF-8 严格解码（个别文件已是 UTF-8），失败再按 encoding（GBK）；统一换行、去行尾空白。"""
    data = path.read_bytes()
    for enc, errors in (("utf-8-sig", "strict"), (encoding, "strict"), (encoding, "replace")):
        try:
            text = data.decode(enc, errors=errors)
            break
        except (UnicodeDecodeError, LookupError):
            continue
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    return "\n".join(line.rstrip() for line in text.split("\n")).strip()


def split_code(text: str, max_chars: int = 1500) -> list[str]:
    """一份源代码一块；超长时按空行分隔的块（基本是一个函数一块）拼到 ≤ max_chars，单块仍超长再按行硬切。"""
    if len(text) <= max_chars:
        return [text]
    blocks = [b.strip("\n") for b in re.split(r"\n\s*\n", text) if b.strip()]
    out: list[str] = []
    buf = ""
    for b in blocks:
        if len(b) > max_chars:
            if buf:
                out.append(buf)
                buf = ""
            cur = ""
            for line in b.split("\n"):
                if cur and len(cur) + len(line) + 1 > max_chars:
                    out.append(cur)
                    cur = ""
                cur = f"{cur}\n{line}" if cur else line
            if cur:
                out.append(cur)
            continue
        if buf and len(buf) + len(b) + 2 > max_chars:
            out.append(buf)
            buf = b
        else:
            buf = f"{buf}\n\n{b}" if buf else b
    if buf:
        out.append(buf)
    return out


_ALGO_FILE = re.compile(r"^(\d+\.\d+)\s*(.*)$")
_LEET_FILE = re.compile(r"(\d+\.\d+)")


def _algo_sort_key(p: Path) -> tuple:
    m = _ALGO_FILE.match(p.stem) or _LEET_FILE.search(p.stem)
    if not m:
        return (10**6, p.stem)
    return tuple(int(x) for x in m.group(1).split(".")) + (p.stem,)


def textbook_chunks(
    cfg: dict,
    root: Path,
    chapters: list[int],
    idx: SyllabusIndex,
    files: dict[str, str],
    exercise_topics: dict | None = None,
) -> list[Chunk]:
    from pypdf import PdfReader

    path = root / cfg["path"]
    if not path.exists():
        log.warning("教材 PDF 不存在，跳过：%s", cfg["path"])
        return []
    files[cfg["path"]] = _file_hash(path)
    reader = PdfReader(str(path))
    sections = read_pdf_outline(reader)
    ranges = chapter_page_ranges(sections, len(reader.pages))
    pages_wanted: list[int] = []
    for n in chapters:
        if n not in ranges:
            log.warning("教材书签里没有第 %s 章，跳过", n)
            continue
        a, b = ranges[n]
        pages_wanted.extend(range(a, b + 1))
    if not pages_wanted:
        return []
    strip = [str(p) for p in cfg.get("strip_lines") or []]
    # 各章章名（奇数页页眉 / 章首页页脚，如"树和二叉树"；抽取时偶尔和下一行粘成"树和二叉树第"）
    strip += [rf"^{re.escape(s.name)}(第)?$" for s in sections if s.level == 0 and s.name]
    mark = bool(cfg.get("mark_scripts", False))
    pages = [(no, pdf_page_text(reader.pages[no - 1], mark)) for no in sorted(set(pages_wanted))]
    resolver = TextbookTopics(
        idx, cfg.get("section_topics"), cfg.get("subsection_topics"),
        cfg.get("exercise_topics") or exercise_topics,
    )
    return chunk_pdf_pages(
        pages,
        source=cfg["path"],
        sections=sections,
        page_offset=int(cfg.get("page_offset", 0)),
        strip_lines=strip,
        margin_notes=bool(cfg.get("margin_notes", False)),
        max_chars=int(cfg.get("max_chars", 900)),
        title_prefix=str(cfg.get("title", "教材")),
        default_title=str(cfg.get("title", "教材")),
        topic_of=resolver,
        kind="textbook",
    )


def slides_chunks(cfg: dict, root: Path, chapters: list[int], idx: SyllabusIndex, files: dict[str, str]) -> list[Chunk]:
    chapter = cfg.get("chapter")
    if chapter is not None and int(chapter) not in chapters:
        return []
    path = root / cfg["path"]
    if not path.exists():
        log.warning("课件不存在，跳过：%s", cfg["path"])
        return []
    files[cfg["path"]] = _file_hash(path)
    if cfg.get("topics") is not None:
        topic_ranges = {tid: _ranges(r) for tid, r in (cfg.get("topics") or {}).items()}
    else:  # 没写 topics：用 syllabus 各知识点的 ppt.slides（ppt.file 与本课件同名的）
        topic_ranges = idx.slide_topics(path.name)
    default = idx.chapter_id(int(chapter)) if chapter is not None else ""

    def topic_of(slide_no: int) -> str:
        for tid, rs in topic_ranges.items():
            if _in_ranges(slide_no, rs):
                return tid
        return default

    return chunk_pptx(
        path,
        root,
        max_chars=int(cfg.get("max_chars", 900)),
        mark_scripts=bool(cfg.get("mark_scripts", False)),
        source=cfg["path"],
        title=str(cfg.get("title") or path.stem),
        topic_of=topic_of,
        kind="slides",
    )


def _code_file_chunks(path: Path, *, source: str, title: str, topic_id: str, encoding: str, max_chars: int, extra: dict) -> list[Chunk]:
    text = read_source_code(path, encoding)
    if not text:
        return []
    parts = split_code(text, max_chars)
    out = []
    for j, piece in enumerate(parts):
        heading = "源代码" if len(parts) == 1 else f"源代码（{j + 1}/{len(parts)}）"
        out.append(Chunk(
            id=_chunk_id(source, j), source=source, topic_id=topic_id, title=title,
            heading=heading, text=piece, kind="code", extra=dict(extra),
        ))
    return out


def code_chunks(cfg: dict, root: Path, chapters: list[int], idx: SyllabusIndex, files: dict[str, str]) -> list[Chunk]:
    base = root / cfg["dir"]
    if not base.exists():
        log.warning("算法源代码目录不存在，跳过：%s", cfg["dir"])
        return []
    enc = str(cfg.get("encoding", "gbk"))
    max_chars = int(cfg.get("max_chars", 1500))
    out: list[Chunk] = []
    for n in chapters:
        d = base / f"第{n}章"
        if not d.exists():
            log.warning("没有第 %s 章的算法源代码：%s", n, _rel(d, root))
            continue
        # 一个算法一份 .cpp；个别算法是一个目录（如 第4章/4.5病毒感染检测/ 下有多份 .cpp），目录里每份 .cpp 各成块
        entries = [f for f in d.glob("*.cpp")] + [x for x in d.iterdir() if x.is_dir()]
        for f in sorted(entries, key=_algo_sort_key):
            m = _ALGO_FILE.match(f.stem if f.is_file() else f.name)
            if not m:
                continue
            no, name = m.group(1), m.group(2).strip()
            topic_id = idx.by_algorithm(no) or idx.chapter_id(n)
            members = [(f, "")] if f.is_file() else [(x, x.stem) for x in sorted(f.glob("*.cpp"))]
            for path, part in members:
                source = _rel(path, root)
                files[source] = _file_hash(path)
                title = f"算法 {no} {name}".strip() + (f"（{part}）" if part else "")
                out += _code_file_chunks(
                    path, source=source, title=title, topic_id=topic_id,
                    encoding=enc, max_chars=max_chars, extra={"algorithms": [no]},
                )
    return out


def leetcode_chunks(cfg: dict, root: Path, chapters: list[int], idx: SyllabusIndex, files: dict[str, str]) -> list[Chunk]:
    dirs = [root / d for d in (cfg.get("dirs") or ([cfg["dir"]] if cfg.get("dir") else []))]
    enc = str(cfg.get("encoding", "gbk"))
    max_chars = int(cfg.get("max_chars", 1500))
    topics = {str(k): str(v) for k, v in (cfg.get("topics") or {}).items()}
    titles = {str(k): str(v) for k, v in (cfg.get("titles") or {}).items()}
    out: list[Chunk] = []
    for n in chapters:
        d = next((x / f"第{n}章-算法练习题" for x in dirs if (x / f"第{n}章-算法练习题").exists()), None)
        if d is None:
            log.warning("没有第 %s 章的 LeetCode 练习题源代码", n)
            continue
        for f in sorted(d.glob("*.cpp"), key=_algo_sort_key):
            m = _LEET_FILE.search(f.stem)
            if not m:
                continue
            no = m.group(1)
            source = _rel(f, root)
            files[source] = _file_hash(f)
            out += _code_file_chunks(
                f, source=source, title=f"算法练习题 {no} {titles.get(no, '')}".strip(),
                topic_id=topics.get(no) or idx.chapter_id(n),
                encoding=enc, max_chars=max_chars, extra={"exercise": no},
            )
    return out


# ---------------------------------------------------------------- 入口

def load_sources_config(pack_dir: Path) -> dict | None:
    p = pack_dir / "sources.yaml"
    if not p.exists():
        return None
    return yaml.safe_load(p.read_text(encoding="utf-8")) or {}


def build_source_chunks(
    pack_dir: Path,
    *,
    chapters: list[int] | None = None,
    root: Path = ROOT,
) -> tuple[list[Chunk], dict[str, str]]:
    """sources.yaml → (块列表, {来源文件相对路径: sha1})。没有 sources.yaml 返回空。chapters 为空时用 yaml 里的 chapters。"""
    cfg = load_sources_config(pack_dir)
    if not cfg:
        return [], {}
    chs = [int(c) for c in (chapters or cfg.get("chapters") or [])]
    if not chs:
        log.warning("sources.yaml 没有指定 chapters，外部资料不入库")
        return [], {}
    idx = load_syllabus_index(pack_dir)
    files: dict[str, str] = {}
    chunks: list[Chunk] = []
    steps = []
    if cfg.get("textbook"):
        ex_topics = (cfg.get("leetcode") or {}).get("topics")  # 教材里的练习题与 LeetCode 源代码挂同一个知识点
        steps.append(("教材", lambda: textbook_chunks(cfg["textbook"], root, chs, idx, files, ex_topics)))
    for s in cfg.get("slides") or []:
        steps.append((f"课件 {s.get('title', '')}", lambda s=s: slides_chunks(s, root, chs, idx, files)))
    if cfg.get("code"):
        steps.append(("算法源代码", lambda: code_chunks(cfg["code"], root, chs, idx, files)))
    if cfg.get("leetcode"):
        steps.append(("LeetCode 源代码", lambda: leetcode_chunks(cfg["leetcode"], root, chs, idx, files)))
    for name, fn in steps:
        try:
            got = fn()
        except Exception as e:  # 单个来源坏了不拖累其它来源
            log.warning("%s 解析失败，已跳过：%s", name, e)
            continue
        log.info("%s：%d 块", name, len(got))
        chunks.extend(got)
    return chunks, files
