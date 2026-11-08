"""把课程包文档切成带元数据的块。

markdown 约定（见 packs/<id>/docs/README.md）：
  `# 标题` → 文档标题；`## <profile-id>` → 学段小节；`### 小标题` → 一个块。
PDF 按页切，再按段落拼到 max_chars 以内，元数据带页码。
  教材模式（`outline_sections=True`，见 chunk_pdf_pages）：页码换成印刷页码、删页眉页脚与页边注、
  按书签把页内文本切到小节、页内三级标题进 heading、记录"算法 x.y"编号，块的知识点由调用方的 topic_of 决定。
PPTX 按幻灯片切，标题占位符 + 正文文本框/表格 + 讲者备注拼成正文，元数据带页码（= 幻灯片序号）。

块的 kind：notes（课程包自写讲义 md）/ textbook（PDF）/ slides（PPT）/ code（源代码），检索时按 kind 微调权重。
"""

from __future__ import annotations

import hashlib
import re
from collections.abc import Callable, Container, Iterable
from dataclasses import asdict, dataclass, field
from pathlib import Path

_H1 = re.compile(r"^#\s+(.+?)\s*$", re.M)
_H2 = re.compile(r"^##\s+(.+?)\s*$", re.M)
_H3 = re.compile(r"^###\s+(.+?)\s*$", re.M)
_PROFILE_ID = re.compile(r"^[\w\-]+$")


@dataclass
class Chunk:
    id: str
    source: str          # 相对 docs/ 的文件名
    topic_id: str        # 文件名去掉后缀
    title: str           # 文档标题
    heading: str         # 块标题（### 或页码）
    text: str
    profile: str | None = None   # 学段小节；None = 所有学段
    page: int | None = None      # 页码：PDF 为印刷页码（无偏移时 = PDF 页序，1 起），PPT 为幻灯片序号
    extra: dict = field(default_factory=dict)
    kind: str = "notes"          # notes / textbook / slides / code（旧索引没有这个字段，读出来当 notes）
    textbook_id: str | None = None  # 教材块属于哪本教材（packs/<pack>/textbooks/<id>.yaml 入库的）；sources.yaml 的教材块为 None

    def to_dict(self) -> dict:
        return asdict(self)


def _chunk_id(source: str, *parts: object) -> str:
    return hashlib.sha1("|".join([source, *map(str, parts)]).encode("utf-8")).hexdigest()[:16]


def _split_long(text: str, max_chars: int) -> list[str]:
    """按段落合并到 max_chars；单段超长再按句号硬切。"""
    if len(text) <= max_chars:
        return [text]
    paras = [p.strip() for p in re.split(r"\n\s*\n", text) if p.strip()]
    out: list[str] = []
    buf = ""
    for p in paras:
        if len(p) > max_chars:
            if buf:
                out.append(buf)
                buf = ""
            sentences = re.split(r"(?<=[。！？；\n])", p)
            cur = ""
            for s in sentences:
                if len(cur) + len(s) > max_chars and cur:
                    out.append(cur.strip())
                    cur = ""
                cur += s
            if cur.strip():
                out.append(cur.strip())
            continue
        if len(buf) + len(p) + 2 > max_chars and buf:
            out.append(buf)
            buf = p
        else:
            buf = f"{buf}\n\n{p}" if buf else p
    if buf:
        out.append(buf)
    return out


def chunk_markdown(path: Path, docs_dir: Path, max_chars: int = 1200) -> list[Chunk]:
    raw = path.read_text(encoding="utf-8")
    source = path.relative_to(docs_dir).as_posix()
    topic_id = path.stem
    m = _H1.search(raw)
    title = m.group(1) if m else topic_id
    body = raw[m.end():] if m else raw

    chunks: list[Chunk] = []
    # 按 ## 切成学段小节；## 之前的内容属于所有学段
    h2_positions = [(mm.start(), mm.end(), mm.group(1)) for mm in _H2.finditer(body)]
    sections: list[tuple[str | None, str]] = []
    if not h2_positions:
        sections.append((None, body))
    else:
        head = body[: h2_positions[0][0]]
        if head.strip():
            sections.append((None, head))
        for i, (start, end, name) in enumerate(h2_positions):
            stop = h2_positions[i + 1][0] if i + 1 < len(h2_positions) else len(body)
            profile = name.strip() if _PROFILE_ID.match(name.strip()) else None
            sections.append((profile, body[end:stop]))

    for profile, sec in sections:
        h3s = [(mm.start(), mm.end(), mm.group(1)) for mm in _H3.finditer(sec)]
        blocks: list[tuple[str, str]] = []
        if not h3s:
            if sec.strip():
                blocks.append((title, sec))
        else:
            lead = sec[: h3s[0][0]]
            if lead.strip():
                blocks.append((title, lead))
            for i, (start, end, name) in enumerate(h3s):
                stop = h3s[i + 1][0] if i + 1 < len(h3s) else len(sec)
                blocks.append((name.strip(), sec[end:stop]))
        for heading, text in blocks:
            text = text.strip()
            if not text:
                continue
            for j, piece in enumerate(_split_long(text, max_chars)):
                chunks.append(
                    Chunk(
                        id=_chunk_id(source, profile, heading, j),
                        source=source,
                        topic_id=topic_id,
                        title=title,
                        heading=heading,
                        text=piece,
                        profile=profile,
                    )
                )
    return chunks


# ---------------------------------------------------------------- PDF

@dataclass
class OutlineSection:
    """PDF 书签里的一项（章 / 节 / 小节，或"习题""小结"这类不带编号的项）。"""

    raw: str                 # 书签原文，如 "5.5.1　遍历二叉树"
    pdf_page: int            # 书签指向的 PDF 页序（1 起）
    level: int = 0           # 0 = 章
    number: str | None = None   # "5.5.1"；章与"习题"等为 None
    name: str = ""           # "遍历二叉树"
    chapter: int | None = None  # 所在章号

    @property
    def label(self) -> str:
        """"5.5.1 遍历二叉树" / "第5章 树和二叉树" / "第5章 习题"。"""
        if self.number:
            return f"{self.number} {self.name}".strip()
        if self.level == 0 or self.chapter is None:
            return _norm_space(self.raw)
        return f"第{self.chapter}章 {self.name}".strip()


_CHAPTER_RE = re.compile(r"^第\s*(\d+)\s*章\s*(.*)$")
_NUMBERED_RE = re.compile(r"^(\d+(?:\.\d+)*)\s*(.*)$")


def _norm_space(s: str) -> str:
    return re.sub(r"\s+", " ", s.replace("　", " ").replace(" ", " ")).strip()


def _squash(s: str) -> str:
    """去掉所有空白，用于书签标题与页内行的比对。"""
    return re.sub(r"[\s　 ]+", "", s)


def parse_outline_title(raw: str, pdf_page: int, level: int, chapter: int | None) -> OutlineSection:
    t = _norm_space(raw)
    m = _CHAPTER_RE.match(t)
    if level == 0 and m:
        return OutlineSection(raw=raw, pdf_page=pdf_page, level=0, name=m.group(2).strip(), chapter=int(m.group(1)))
    m = _NUMBERED_RE.match(t)
    if m:
        return OutlineSection(raw=raw, pdf_page=pdf_page, level=level, number=m.group(1), name=m.group(2).strip(), chapter=chapter)
    return OutlineSection(raw=raw, pdf_page=pdf_page, level=level, name=t, chapter=chapter)


def read_pdf_outline(reader) -> list[OutlineSection]:
    """把 pypdf 的（嵌套）书签摊平成按出现顺序排列的列表，并补上所在章号。"""
    out: list[OutlineSection] = []

    def walk(items, level: int, chapter: int | None) -> None:
        current = chapter
        for o in items:
            if isinstance(o, list):
                walk(o, level + 1, current)
                continue
            try:
                page = reader.get_destination_page_number(o) + 1
            except Exception:
                continue
            sec = parse_outline_title(str(o.title), page, level, chapter)
            if level == 0:
                current = sec.chapter
            out.append(sec)

    walk(reader.outline or [], 0, None)
    return out


def chapter_page_ranges(sections: list[OutlineSection], n_pages: int) -> dict[int, tuple[int, int]]:
    """章号 → (起始 PDF 页, 结束 PDF 页)：从本章书签页到下一个顶层书签页的前一页。"""
    tops = [s for s in sections if s.level == 0]
    out: dict[int, tuple[int, int]] = {}
    for i, s in enumerate(tops):
        if s.chapter is None:
            continue
        end = tops[i + 1].pdf_page - 1 if i + 1 < len(tops) else n_pages
        out[s.chapter] = (s.pdf_page, max(s.pdf_page, end))
    return out


# 符号字体与连字的私有码位 → 正常字符；"q-->data" 是教材排版里 "->" 的抽取结果
_GLYPHS = {"": "•", "": "•", "ﬁ": "fi", "ﬂ": "fl", "": "⌊", "": "⌋", "": "⌈", "": "⌉"}
_ARROW = re.compile(r"-\s?-\s?>|-\s?＞|－＞")
_PUA = re.compile("[-]")


def _normalize_glyphs(s: str) -> str:
    for k, v in _GLYPHS.items():
        s = s.replace(k, v)
    s = _PUA.sub("•", s)  # 其余符号字体私有码位多是项目符号
    return _ARROW.sub("->", s)


def _render_scripts(frags: list[tuple[str, float, float, bool]]) -> str:
    """pypdf visitor 片段 (text, 字号, 基线 y, 位置未知) → 文本；小字号且抬高的写成 ^x / ^(xy)，压低的写成 _x。

    教材里 2^k−1、n_0 这类上下标是单独的小字号文本段；直接 extract_text 会变成 "2k − 1"。
    """
    sizes = sorted(sz for t, sz, _y, unknown in frags if t.strip() and not unknown and sz > 2)
    if not sizes:
        return "".join(t for t, *_ in frags)
    body = sizes[len(sizes) // 2]
    out: list[str] = []
    group_mode: str | None = None
    group: list[str] = []
    last_y: float | None = None

    def flush() -> None:
        nonlocal group, group_mode
        if group_mode and group:
            raw = "".join(group)
            core = raw.strip()
            lead = raw[: len(raw) - len(raw.lstrip())]
            tail = raw[len(raw.rstrip()):]
            mark = "^" if group_mode == "sup" else "_"
            if core:
                out.append(f"{lead}{mark}{core if len(core) == 1 else '(' + core + ')'}{tail}")
            else:
                out.append(raw)
        group, group_mode = [], None

    for text, size, y, unknown in frags:
        mode = None
        if not unknown and 2 < size < body * 0.8 and last_y is not None and text.strip():
            dy = y - last_y
            if 1.0 < dy < body * 0.9:
                mode = "sup"
            elif -body * 0.5 < dy < -0.3:
                mode = "sub"
        if mode is None and group_mode is not None and not text.strip() and "\n" not in text:
            group.append(text)  # 上标里的空格（"i − 1"）不打断分组
            continue
        if mode is None:
            flush()
            out.append(text)
            if not unknown and size >= body * 0.8 and text.strip():
                last_y = y
        else:
            if group_mode != mode:
                flush()
                group_mode = mode
            group.append(text)
    flush()
    return "".join(out)


def pdf_page_text(page, mark_scripts: bool = False) -> str:
    """一页 PDF 的文本；mark_scripts=True 时用 visitor 识别上下标（失败就退回普通抽取）。"""
    if not mark_scripts:
        return page.extract_text() or ""
    frags: list[tuple[str, float, float, bool]] = []

    def visit(text, cm, tm, _font, font_size):
        unknown = not tm or (tm[4] == 0 and tm[5] == 0)
        size = abs((font_size or 1.0) * (tm[0] if tm else 1.0))
        frags.append((text, size, float(tm[5]) if tm else 0.0, unknown))

    try:
        plain = page.extract_text(visitor_text=visit) or ""
    except Exception:
        return page.extract_text() or ""
    rendered = _render_scripts(frags)
    return rendered if rendered.strip() else plain


_MARGIN_PUNCT = re.compile(r"[。，；：、！？（）()\[\]{}=;]")
_HAS_CJK = re.compile(r"[一-鿿]")


def clean_page_lines(
    text: str,
    strip_lines: Iterable[re.Pattern | str] = (),
    *,
    header_zone: int = 6,
    footer_zone: int = 3,
    margin_notes: bool = False,
) -> list[str]:
    """删页眉页脚（只在页首 header_zone 行、页尾 footer_zone 行里按 strip_lines 正则删）与页边注，去空行。

    页边注：教材页边的微课二维码标签（如"中序遍历的 / 递归算法"），抽取时总在页尾、以一个空行结尾，
    每行很短、不带标点。margin_notes=True 时从页尾往前删掉这样的行。
    """
    pats = [re.compile(p) if isinstance(p, str) else p for p in strip_lines]
    lines = [_normalize_glyphs(line).rstrip() for line in text.split("\n")]
    if margin_notes and len(lines) >= 2 and not lines[-1].strip():
        lines.pop()
        dropped = 0
        while lines and dropped < 6:
            s = lines[-1].strip()
            if s and len(s) <= 8 and _HAS_CJK.search(s) and not _MARGIN_PUNCT.search(s):
                lines.pop()
                dropped += 1
            else:
                break
    if pats:
        n = len(lines)
        keep = []
        for i, line in enumerate(lines):
            in_zone = i < header_zone or i >= n - footer_zone
            if in_zone and any(p.search(line.strip()) for p in pats):
                continue
            keep.append(line)
        lines = keep
    return [line for line in lines if line.strip()]


# 页内三级标题："1．遍历二叉树算法描述"、"2. 并查集的优化"、"2．KMP 算法"、"1．B- 树的定义"
_SUB_RE = re.compile(r"^([1-9]\d?)\s*[．.]\s*([一-鿿A-Za-z][^。，；]{0,24})$")
# 算法标题行："算法 5.2　中序遍历的非递归算法"
_ALGO_TITLE_RE = re.compile(r"^算法\s*(\d+\.\d+)(?![.\d])[\s　]+\S")
ALGO_REF_RE = re.compile(r"算法\s*(\d+\.\d+)(?![.\d])")
# 教材 x.10 节的练习题标题："【算法练习题 5.3】 LeetCode 515 …"；在算法号集合里记作 "练习题5.3"
_EXERCISE_RE = re.compile(r"^【算法练习题\s*(\d+\.\d+)】")
EXERCISE_PREFIX = "练习题"
_CODE_RE = re.compile(
    r"(^[\s　]*[{}]|[{};]\s*(//.*)?$|^[\s　]*//|^[　]{2,}|^[\s　]+[A-Za-z_]"
    r"|^[\s　]*(if|else|while|for|return|void|int|char|bool|Status|typedef|struct|switch|case|break|do)\b)"
)
_ITEM_RE = re.compile(r"^[\s　]*(（\d+）|\(\d+\)|[①-⑳]|•|【|图\s*\d|表\s*\d|算法\s*\d|性质\s*\d|例\s*\d|案例\s*\d|[A-D]．|证明)")


def _algo_key(a: str) -> tuple[int, ...]:
    return tuple(int(x) for x in a.split("."))


def _join_prose(a: str, b: str) -> str:
    if a and b and a[-1].isascii() and a[-1].isalnum() and b[0].isascii() and b[0].isalnum():
        return f"{a} {b}"
    return a + b


@dataclass
class _Para:
    page: int
    section: OutlineSection | None
    sub: str | None
    algo: str | None
    code: bool
    exercise: str | None = None
    lines: list[str] = field(default_factory=list)
    topic: str = ""

    def algos(self) -> set[str]:
        """段内出现的算法号 + 段首所属算法 + 所属练习题（"练习题5.3"）。"""
        out = set(ALGO_REF_RE.findall(self.text))
        if self.algo:
            out.add(self.algo)
        if self.exercise:
            out.add(EXERCISE_PREFIX + self.exercise)
        return out

    @property
    def text(self) -> str:
        if self.code:
            return "\n".join(self.lines)
        out = ""
        for line in self.lines:
            out = _join_prose(out, line.strip())
        return out


def chunk_pdf_pages(
    pages: Iterable[tuple[int, str]],
    *,
    source: str,
    sections: list[OutlineSection] | None = None,
    page_offset: int = 0,
    strip_lines: Iterable[re.Pattern | str] = (),
    margin_notes: bool = False,
    max_chars: int = 900,
    title_prefix: str | None = None,
    default_title: str = "",
    default_topic: str = "",
    topic_of: Callable[[OutlineSection | None, str | None, int, set[str]], str] | None = None,
    kind: str = "textbook",
) -> list[Chunk]:
    """"(PDF 页序, 页文本) 列表 → 块"的纯函数（不碰文件，便于测试）。

    sections 为 None：每页一块（超长再按段落切），heading = "第 N 页"。
    sections 给出时（教材模式）：书签标题所在行把页内文本切成小节；段落按小节 + 页内三级标题 + 知识点归组，
    同一页、同一小节、同一知识点内拼到 ≤ max_chars；title = "<title_prefix> 5.5.1 遍历二叉树"，
    heading = "5.5.1 遍历二叉树 · 3．二叉树遍历算法的应用"，extra = {section, algorithms, pdf_page}。
    page 一律是印刷页码（PDF 页序 − page_offset）。
    """
    pats = list(strip_lines)
    pages = list(pages)
    chunks: list[Chunk] = []

    if sections is None:
        for pdf_no, raw in pages:
            printed = pdf_no - page_offset
            if pats or margin_notes:
                text = "\n".join(clean_page_lines(raw, pats, margin_notes=margin_notes)).strip()
            else:
                text = (raw or "").strip()
            if not text:
                continue
            title = f"{title_prefix} 第 {printed} 页".strip() if title_prefix else default_title
            for j, piece in enumerate(_split_long(text, max_chars)):
                chunks.append(Chunk(
                    id=_chunk_id(source, printed, j), source=source, topic_id=default_topic, title=title,
                    heading=f"第 {printed} 页", text=piece, page=printed, kind=kind,
                ))
        return chunks

    order = {id(s): i for i, s in enumerate(sections)}
    by_page: dict[int, list[OutlineSection]] = {}
    for s in sections:
        by_page.setdefault(s.pdf_page, []).append(s)

    first_pdf = pages[0][0] if pages else 0
    cur: OutlineSection | None = None
    for s in sections:
        if s.pdf_page < first_pdf:
            cur = s
    sub: str | None = None
    algo: str | None = None          # 当前所属算法：算法标题行或正文提到"算法 x.y"后生效，换小节 / 三级标题时清空
    exercise: str | None = None      # 当前所属练习题："【算法练习题 5.3】"之后生效，换小节时清空
    paras: list[_Para] = []

    def resolve(p: _Para) -> str:
        if topic_of is None:
            return default_topic
        return topic_of(p.section, p.sub, p.page, p.algos()) or default_topic

    for pdf_no, raw in pages:
        printed = pdf_no - page_offset
        lines = clean_page_lines(raw, pats, margin_notes=margin_notes)
        starts = sorted(by_page.get(pdf_no, []), key=lambda s: order[id(s)])
        marks: dict[int, list[OutlineSection]] = {}
        pos = 0
        for s in starts:
            target = _squash(s.raw)
            idx = None
            for i in range(pos, len(lines)):
                sq = _squash(lines[i])
                if sq == target or (len(target) >= 4 and sq.startswith(target) and len(sq) - len(target) <= 2):
                    idx = i
                    break
            if idx is None:
                marks.setdefault(pos, []).append(s)  # 没找到标题行：从当前位置（通常是页首）算起
            else:
                marks.setdefault(idx, []).append(s)
                pos = idx + 1
        para: _Para | None = None
        for i, line in enumerate(lines):
            is_title_line = False
            if i in marks:
                for s in marks[i]:
                    if _squash(lines[i]) and _squash(s.raw) and _squash(lines[i]).startswith(_squash(s.raw)):
                        is_title_line = True
                    cur, sub, algo, exercise = s, None, None, None
                para = None
            if is_title_line:
                continue
            stripped = line.strip()
            m_sub = _SUB_RE.match(stripped)
            if m_sub and not _CODE_RE.search(line):
                sub, algo = stripped, None
                para = None
            m_algo = _ALGO_TITLE_RE.match(stripped)
            if m_algo and len(stripped) <= 40:
                algo = m_algo.group(1)
                para = None
            m_ex = _EXERCISE_RE.match(stripped)
            if m_ex:
                exercise, algo = m_ex.group(1), None
                para = None
            code = bool(_CODE_RE.search(line)) and not m_sub and not m_algo
            new_para = (
                para is None
                or para.code != code
                or (not code and (
                    _ITEM_RE.match(line)
                    or len(para.lines[-1].strip()) < 30
                ))
            )
            if new_para:
                para = _Para(page=printed, section=cur, sub=sub, algo=algo, code=code, exercise=exercise)
                paras.append(para)
            para.lines.append(line)
            if not code and not m_algo:
                refs = ALGO_REF_RE.findall(line)
                if refs:
                    algo = refs[-1]  # "如算法 5.2 所示"：后面的段落多半在讲这个算法

    for p in paras:
        p.topic = resolve(p)

    # 同一页、同一小节、同一知识点的相邻段落拼块
    groups: list[list[_Para]] = []
    for p in paras:
        last = groups[-1][-1] if groups else None
        if last is not None and last.page == p.page and last.section is p.section and last.topic == p.topic:
            groups[-1].append(p)
        else:
            groups.append([p])

    seen_keys: dict[tuple, int] = {}
    for g in groups:
        sec = g[0].section
        key = (g[0].page, sec.raw if sec else "", g[0].topic)
        occ = seen_keys.get(key, 0)
        seen_keys[key] = occ + 1
        label = sec.label if sec else default_title
        title = f"{title_prefix} {label}".strip() if title_prefix else label
        pieces: list[tuple[str, list[_Para]]] = []
        buf: list[str] = []
        buf_paras: list[_Para] = []
        size = 0
        for p in g:
            t = p.text.strip()
            if not t:
                continue
            if len(t) > max_chars:
                parts = _split_long(t, max_chars)
                lead_paras: list[_Para] = []
                if buf and size < 150:  # 太碎的开头并进长段的第一块
                    parts[0] = "\n\n".join(buf) + "\n\n" + parts[0]
                    lead_paras = buf_paras
                elif buf:
                    pieces.append(("\n\n".join(buf), buf_paras))
                buf, buf_paras, size = [], [], 0
                for k, part in enumerate(parts):
                    pieces.append((part, (lead_paras + [p]) if k == 0 else [p]))
                continue
            if buf and size + len(t) + 2 > max_chars and size >= 150:  # 太碎的开头（如"基本操作P："）并进下一段
                pieces.append(("\n\n".join(buf), buf_paras))
                buf, buf_paras, size = [], [], 0
            buf.append(t)
            buf_paras.append(p)
            size += len(t) + 2
        if buf:
            pieces.append(("\n\n".join(buf), buf_paras))
        for j, (text, ps) in enumerate(pieces):
            subs: list[str] = []
            for p in ps:
                if p.sub and p.sub not in subs:
                    subs.append(p.sub)
            heading = label + (" · " + " / ".join(subs) if subs else "")
            algos = set(ALGO_REF_RE.findall(text)) | {p.algo for p in ps if p.algo}
            exercises = sorted({p.exercise for p in ps if p.exercise}, key=_algo_key)
            extra = {
                "section": (sec.number or sec.label) if sec else "",
                "algorithms": sorted(algos, key=_algo_key),
                "pdf_page": g[0].page + page_offset,
            }
            if exercises:
                extra["exercises"] = exercises
            chunks.append(Chunk(
                id=_chunk_id(source, g[0].page, sec.raw if sec else "", g[0].topic, occ, j),
                source=source,
                topic_id=g[0].topic,
                title=title,
                heading=heading,
                text=text,
                page=g[0].page,
                kind=kind,
                extra=extra,
            ))
    return chunks


def chunk_pdf(
    path: Path,
    docs_dir: Path,
    max_chars: int = 900,
    *,
    page_offset: int = 0,
    strip_lines: Iterable[re.Pattern | str] | None = None,
    outline_sections: bool = False,
    page_filter: Container[int] | Callable[[int], bool] | None = None,
    mark_scripts: bool = False,
    margin_notes: bool = False,
    title_prefix: str | None = None,
    topic_of: Callable[[OutlineSection | None, str | None, int, set[str]], str] | None = None,
    source: str | None = None,
    kind: str = "textbook",
) -> list[Chunk]:
    """PDF → 块。只传前三个参数时保持原行为（每页一块、页码 = PDF 页序、topic = 文件名）。

    page_offset：印刷页 = PDF 页序 − page_offset；strip_lines：页眉页脚正则；outline_sections：按书签切小节；
    page_filter：只读这些 PDF 页（集合或判定函数）；mark_scripts：识别上下标；topic_of：(小节, 三级标题, 印刷页, 算法号集合) → topic。
    """
    from pypdf import PdfReader

    source = source or path.relative_to(docs_dir).as_posix()
    reader = PdfReader(str(path))
    sections = read_pdf_outline(reader) if outline_sections else None
    pages: list[tuple[int, str]] = []
    for no, page in enumerate(reader.pages, start=1):
        if page_filter is not None:
            ok = page_filter(no) if callable(page_filter) else no in page_filter
            if not ok:
                continue
        pages.append((no, pdf_page_text(page, mark_scripts)))
    return chunk_pdf_pages(
        pages,
        source=source,
        sections=sections,
        page_offset=page_offset,
        strip_lines=strip_lines or (),
        margin_notes=margin_notes,
        max_chars=max_chars,
        title_prefix=title_prefix,
        default_title=path.stem,
        default_topic=path.stem,
        topic_of=topic_of,
        kind=kind,
    )


# ---------------------------------------------------------------- PPTX

def _run_script(run) -> str | None:
    """run 的上下标：a:rPr@baseline > 0 为上标、< 0 为下标。"""
    rpr = getattr(run._r, "rPr", None)
    if rpr is None:
        return None
    b = rpr.get("baseline")
    try:
        v = int(b) if b is not None else 0
    except ValueError:
        return None
    return "sup" if v > 0 else "sub" if v < 0 else None


def _paragraph_text(p, mark_scripts: bool) -> str:
    """段落文本；mark_scripts 时把上标写成 ^x / ^(xy)、下标写成 _x（"2k-1" → "2^k-1"）。"""
    if not mark_scripts:
        return p.text
    runs = list(p.runs)
    if not any(_run_script(r) for r in runs):
        return p.text
    # 相邻同类上下标 run 合成一组（"2" + 上标 "k" + 上标 "-1" → "2^(k-1)"）
    groups: list[tuple[str | None, str]] = []
    for r in runs:
        mode = _run_script(r) if r.text.strip() else None
        if groups and groups[-1][0] == mode and mode is not None:
            groups[-1] = (mode, groups[-1][1] + r.text)
        else:
            groups.append((mode, r.text))
    out = ""
    for mode, t in groups:
        core = t.strip()
        if mode and core:
            mark = "^" if mode == "sup" else "_"
            out += mark + (core if len(core) == 1 else f"({core})")
        else:
            out += t
    return out


def _shape_texts(shapes, skip_id: int | None = None, mark_scripts: bool = False) -> list[str]:
    """遍历一组 shape 提取文字；GroupShape 递归展开其子 shape，不整体跳过。"""
    from pptx.enum.shapes import MSO_SHAPE_TYPE

    parts: list[str] = []
    for shape in shapes:
        if skip_id is not None and shape.shape_id == skip_id:
            continue
        if shape.shape_type == MSO_SHAPE_TYPE.GROUP:
            parts.extend(_shape_texts(shape.shapes, mark_scripts=mark_scripts))
            continue
        if shape.has_text_frame:
            t = "\n".join(
                _paragraph_text(p, mark_scripts) for p in shape.text_frame.paragraphs if p.text.strip()
            )
            t = t.strip()
            if t:
                parts.append(t)
        elif shape.has_table:
            for row in shape.table.rows:
                cells = [c.text.strip() for c in row.cells]
                row_text = " | ".join(c for c in cells if c)
                if row_text:
                    parts.append(row_text)
    return parts


def _pptx_slide_text(slide, mark_scripts: bool = False) -> str:
    """一张幻灯片的正文：标题占位符 + 其余文本框/表格/分组内文字（按 shape 原始顺序）+ 讲者备注。"""
    title_shape = slide.shapes.title
    if title_shape is not None and not title_shape.has_text_frame:
        title_shape = None  # 标题占位符里放的是表格 / 图（第 8 章课件有），当普通 shape 处理
    title_id = title_shape.shape_id if title_shape is not None else None
    title_text = ""
    if title_shape is not None:
        title_text = "\n".join(
            _paragraph_text(p, mark_scripts) for p in title_shape.text_frame.paragraphs
        ).strip() if (mark_scripts and title_shape.has_text_frame) else (title_shape.text or "").strip()

    parts: list[str] = []
    if title_text:
        parts.append(title_text)

    parts.extend(_shape_texts(slide.shapes, skip_id=title_id, mark_scripts=mark_scripts))

    if slide.has_notes_slide:
        notes_tf = slide.notes_slide.notes_text_frame
        notes = (notes_tf.text or "").strip() if notes_tf is not None else ""
        if notes:
            parts.append(f"讲者备注：{notes}")

    return "\n\n".join(parts).strip()


def chunk_pptx(
    path: Path,
    docs_dir: Path,
    max_chars: int = 900,
    *,
    mark_scripts: bool = False,
    source: str | None = None,
    title: str | None = None,
    topic_of: Callable[[int], str] | None = None,
    kind: str = "slides",
) -> list[Chunk]:
    """PPTX → 每页一块（超长再切）。只传前三个参数时保持原行为（title / topic = 文件名）。"""
    from pptx import Presentation

    source = source or path.relative_to(docs_dir).as_posix()
    prs = Presentation(str(path))
    chunks: list[Chunk] = []
    for slide_no, slide in enumerate(prs.slides, start=1):
        text = _pptx_slide_text(slide, mark_scripts=mark_scripts)
        if not text:
            continue
        topic_id = topic_of(slide_no) if topic_of else path.stem
        for j, piece in enumerate(_split_long(text, max_chars)):
            chunks.append(
                Chunk(
                    id=_chunk_id(source, slide_no, j),
                    source=source,
                    topic_id=topic_id,
                    title=title or path.stem,
                    heading=f"第 {slide_no} 页",
                    text=piece,
                    page=slide_no,
                    kind=kind,
                )
            )
    return chunks


def chunk_file(path: Path, docs_dir: Path) -> list[Chunk]:
    suffix = path.suffix.lower()
    if suffix == ".md":
        return chunk_markdown(path, docs_dir)
    if suffix == ".pdf":
        return chunk_pdf(path, docs_dir)
    if suffix == ".pptx":
        return chunk_pptx(path, docs_dir)
    return []


def _is_office_lock_file(p: Path) -> bool:
    """Word/PPT/Excel 打开时的 `~$xxx` 锁文件，以及 LibreOffice 的 `.~lock.xxx#` 锁文件。"""
    name = p.name
    if name.startswith("~$"):
        return True
    if name.startswith(".~lock.") and name.endswith("#"):
        return True
    return False


def iter_doc_files(docs_dir: Path) -> list[Path]:
    files = []
    for p in sorted(docs_dir.rglob("*")):
        if (
            p.is_file()
            and p.suffix.lower() in {".md", ".pdf", ".pptx"}
            and p.name.lower() != "readme.md"
            and not _is_office_lock_file(p)
        ):
            files.append(p)
    return files
