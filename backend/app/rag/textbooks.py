"""教材 PDF 入库（比赛版施工说明 §3）：packs/<pack>/textbooks/<id>.yaml 的 `pdf + page_offset` → 按印刷页切块。

- 抽文字用 poppler 的 pdftotext（UTF-8，按页以换页符分隔）。义务教育信息科技教学指南是横版两栏（左栏正文、右栏教学提示），
  页面宽 > 高或 yaml 写了 `layout: two-column` 时用 `pdftotext -x -y -W -H` 先裁左半、再裁右半，按左 → 右拼成一页。
- 印刷页码 = PDF 页序 − page_offset；印刷页码 < 1 的（封面、目录前的页）跳过，文字太少（< MIN_CHARS）的页跳过。
- 每页归到一课：页码落在某课 `pages` 区间里的那课，否则取起始页 ≤ 该页的最后一课；第一课之前的页（前言、目录）跳过。
- 块：kind = textbook，textbook_id = 教材 id，page = 印刷页码，profile = 教材的学段（检索时按学段过滤），
  topic_id = 该课映射的第一个知识点（暂未收录的课为空串，只在全库检索时出现），title = "浙教版 选必 4 2.4 决策树"，
  heading = 本页所在的第三级小节（没有就是课名），extra = {lesson_id, unit_id}。一页太长按段落切到 max_chars。
"""

from __future__ import annotations

import hashlib
import logging
import math
import re
import shutil
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path

from ..config import ROOT
from ..packs.loader import Lesson, Pack, Textbook, Unit
from .chunker import Chunk, _chunk_id, _split_long

log = logging.getLogger("wickmind.ingest")

MIN_CHARS = 30


def poppler_exe(name: str) -> str:
    """pdftotext / pdfinfo：先找当前 conda 环境的 Library/bin（poppler 新版），再找 PATH
    （Git for Windows 自带的老版 pdftotext 不支持按区域裁切，-x/-W 会报错退出）。"""
    for base in (Path(sys.executable).parent, Path(sys.base_prefix)):
        p = base / "Library" / "bin" / f"{name}.exe"
        if p.is_file():
            return str(p)
    found = shutil.which(name)
    if found:
        return found
    raise FileNotFoundError(f"找不到 {name}（poppler），请装到 PATH 或 conda 环境的 Library/bin")


def _run(args: list[str]) -> str:
    out = subprocess.run(args, capture_output=True, check=True)
    return out.stdout.decode("utf-8", errors="replace")


def page_size(pdf: Path) -> tuple[float, float]:
    """第 1 页的宽高（pt）。"""
    text = _run([poppler_exe("pdfinfo"), "-f", "1", "-l", "1", str(pdf)])
    m = re.search(r"Page\s+1\s+size:\s*([\d.]+)\s*x\s*([\d.]+)", text) or re.search(r"Page size:\s*([\d.]+)\s*x\s*([\d.]+)", text)
    if not m:
        raise ValueError(f"读不出 {pdf.name} 的页面尺寸")
    return float(m.group(1)), float(m.group(2))


def extract_pages(pdf: Path, two_column: bool | None = None) -> list[str]:
    """PDF 每页的文字（下标 0 = 第 1 页）。two_column 为 None 时按页面宽 > 高判断。"""
    exe = poppler_exe("pdftotext")
    w, h = page_size(pdf)
    if two_column is None:
        two_column = w > h
    if not two_column:
        return _run([exe, "-enc", "UTF-8", str(pdf), "-"]).split("\f")
    half, hh = math.ceil(w / 2), math.ceil(h) + 1
    left = _run([exe, "-enc", "UTF-8", "-x", "0", "-y", "0", "-W", str(half), "-H", str(hh), str(pdf), "-"]).split("\f")
    right = _run([exe, "-enc", "UTF-8", "-x", str(half), "-y", "0", "-W", str(half), "-H", str(hh), str(pdf), "-"]).split("\f")
    n = max(len(left), len(right))
    left += [""] * (n - len(left))
    right += [""] * (n - len(right))
    return [f"{a.rstrip()}\n\n{b.strip()}".strip() for a, b in zip(left, right)]


def clean_page(text: str) -> str:
    """去掉行首尾空白、只有页码的行、连续空行。"""
    lines = []
    for ln in text.splitlines():
        ln = ln.strip()
        if re.fullmatch(r"[-—\s]*\d{1,3}[-—\s]*", ln):
            continue
        lines.append(ln)
    out = re.sub(r"\n{3,}", "\n\n", "\n".join(lines))
    return out.strip()


def lesson_of_page(tb: Textbook, page: int) -> tuple[Unit, Lesson] | None:
    """印刷页 → 课：落在 pages 区间里的优先，否则起始页 ≤ page 的最后一课；在第一课之前返回 None。"""
    seq = [(u, ls) for u, ls in tb.iter_lessons() if ls.first_page is not None]
    for u, ls in seq:
        if ls.pages and ls.pages[0] <= page <= ls.pages[1]:
            return u, ls
    # 单元的引言页（单元起始页 ~ 第一课之前）归到该单元的第一课
    starts = []
    for u in tb.units:
        firsts = [ls for ls in u.lessons if ls.first_page is not None]
        for k, ls in enumerate(firsts):
            start = min(ls.first_page, u.page) if (k == 0 and u.page is not None) else ls.first_page
            starts.append((start, u, ls))
    best = None
    for start, u, ls in sorted(starts, key=lambda x: x[0]):
        if start <= page:
            best = (u, ls)
    return best


def _heading(ls: Lesson, page: int) -> str:
    secs = [s for s in ls.sections if s.page is not None and s.page <= page]
    if secs:
        s = max(secs, key=lambda s: s.page)
        return f"{s.number} {s.title}".strip()
    return ls.label()


def textbook_chunks(
    pack: Pack,
    tb: Textbook,
    *,
    root: Path = ROOT,
    extract: Callable[[Path, bool | None], list[str]] = extract_pages,
    max_chars: int = 1200,
) -> tuple[list[Chunk], dict[str, str]]:
    """一本教材的块 + {pdf 相对路径: sha1}。没有 pdf / 文件不在返回空。"""
    if not tb.pdf:
        log.warning("教材 %s 没有 pdf，跳过", tb.id)
        return [], {}
    path = (root / tb.pdf).resolve()
    if not path.is_file():
        log.warning("教材 %s 的 PDF 不存在：%s", tb.id, tb.pdf)
        return [], {}
    rel = Path(tb.pdf).as_posix()
    hashes = {rel: hashlib.sha1(path.read_bytes()).hexdigest()}
    layout = (tb.layout or "").strip().lower()
    two_col = True if layout == "two-column" else (False if layout in ("single", "one-column") else None)
    pages = extract(path, two_col)
    chunks: list[Chunk] = []
    for i, raw in enumerate(pages, start=1):
        printed = i - tb.page_offset
        if printed < 1:
            continue
        text = clean_page(raw)
        if len(text) < MIN_CHARS:
            continue
        loc = lesson_of_page(tb, printed)
        if loc is None:
            continue
        unit, ls = loc
        title = f"{tb.label()} {ls.label()}".strip()
        heading = _heading(ls, printed)
        for j, piece in enumerate(_split_long(text, max_chars)):
            chunks.append(Chunk(
                id=_chunk_id(rel, tb.id, printed, j),
                source=rel,
                topic_id=ls.topics[0] if ls.topics else "",
                title=title,
                heading=heading,
                text=piece,
                profile=tb.profile,
                page=printed,
                extra={"lesson_id": ls.id, "unit_id": unit.id},
                kind="textbook",
                textbook_id=tb.id,
            ))
    return chunks, hashes


def resolve_textbooks(pack: Pack, ids: list[str] | str | None) -> list[Textbook]:
    """--textbooks 的值："all" = 本包所有带 pdf 的教材；逗号分隔的 id 列表；不认识的 id 报错。"""
    if not ids:
        return []
    if isinstance(ids, str):
        ids = [x.strip() for x in ids.split(",") if x.strip()]
    if ids == ["all"]:
        return [tb for tb in pack.textbooks.values() if tb.pdf]
    out = []
    for tid in ids:
        tb = pack.textbook(tid)
        if tb is None:
            raise KeyError(f"课程包 {pack.id} 没有教材 {tid}（可选 {sorted(pack.textbooks)}）")
        out.append(tb)
    return out
