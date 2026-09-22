"""把课程包文档切成带元数据的块。

markdown 约定（见 packs/<id>/docs/README.md）：
  `# 标题` → 文档标题；`## <profile-id>` → 学段小节；`### 小标题` → 一个块。
PDF 按页切，再按段落拼到 max_chars 以内，元数据带页码。
PPTX 按幻灯片切，标题占位符 + 正文文本框/表格 + 讲者备注拼成正文，元数据带页码（= 幻灯片序号）。
"""

from __future__ import annotations

import hashlib
import re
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
    page: int | None = None      # PDF 页码（1 起）
    extra: dict = field(default_factory=dict)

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


def chunk_pdf(path: Path, docs_dir: Path, max_chars: int = 900) -> list[Chunk]:
    from pypdf import PdfReader

    source = path.relative_to(docs_dir).as_posix()
    topic_id = path.stem
    reader = PdfReader(str(path))
    chunks: list[Chunk] = []
    for page_no, page in enumerate(reader.pages, start=1):
        text = (page.extract_text() or "").strip()
        if not text:
            continue
        for j, piece in enumerate(_split_long(text, max_chars)):
            chunks.append(
                Chunk(
                    id=_chunk_id(source, page_no, j),
                    source=source,
                    topic_id=topic_id,
                    title=path.stem,
                    heading=f"第 {page_no} 页",
                    text=piece,
                    page=page_no,
                )
            )
    return chunks


def _shape_texts(shapes, skip_id: int | None = None) -> list[str]:
    """遍历一组 shape 提取文字；GroupShape 递归展开其子 shape，不整体跳过。"""
    from pptx.enum.shapes import MSO_SHAPE_TYPE

    parts: list[str] = []
    for shape in shapes:
        if skip_id is not None and shape.shape_id == skip_id:
            continue
        if shape.shape_type == MSO_SHAPE_TYPE.GROUP:
            parts.extend(_shape_texts(shape.shapes))
            continue
        if shape.has_text_frame:
            t = "\n".join(p.text for p in shape.text_frame.paragraphs if p.text.strip())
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


def _pptx_slide_text(slide) -> str:
    """一张幻灯片的正文：标题占位符 + 其余文本框/表格/分组内文字（按 shape 原始顺序）+ 讲者备注。"""
    title_shape = slide.shapes.title
    title_id = title_shape.shape_id if title_shape is not None else None
    title_text = (title_shape.text or "").strip() if title_shape is not None else ""

    parts: list[str] = []
    if title_text:
        parts.append(title_text)

    parts.extend(_shape_texts(slide.shapes, skip_id=title_id))

    if slide.has_notes_slide:
        notes_tf = slide.notes_slide.notes_text_frame
        notes = (notes_tf.text or "").strip() if notes_tf is not None else ""
        if notes:
            parts.append(f"讲者备注：{notes}")

    return "\n\n".join(parts).strip()


def chunk_pptx(path: Path, docs_dir: Path, max_chars: int = 900) -> list[Chunk]:
    from pptx import Presentation

    source = path.relative_to(docs_dir).as_posix()
    topic_id = path.stem
    prs = Presentation(str(path))
    chunks: list[Chunk] = []
    for slide_no, slide in enumerate(prs.slides, start=1):
        text = _pptx_slide_text(slide)
        if not text:
            continue
        for j, piece in enumerate(_split_long(text, max_chars)):
            chunks.append(
                Chunk(
                    id=_chunk_id(source, slide_no, j),
                    source=source,
                    topic_id=topic_id,
                    title=path.stem,
                    heading=f"第 {slide_no} 页",
                    text=piece,
                    page=slide_no,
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
