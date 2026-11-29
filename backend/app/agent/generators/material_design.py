"""学习资料的排版（讲义 / 习题 docx、课件 pptx）：游戏版 kid / teen 两套配色，干净的 16:9 课件与 A4 讲义。

现场生成（generators/material.py）与预生成（tools/scenegen/materials.py）共用这里，两边版式一致。
内容结构（cfg）与 material.py 相同：
  讲义 / 课件 {title, subtitle, sections[{heading, ref?, bullets[], body?, example?, answer?, notes?}]}
  习题        {title, subtitle, items[{type_label, difficulty, question, lines[], code?, answer, explanation?, scoring?, ref?, source?}]}
可选 look = {style: kid|teen, cover: 封面图路径（webp / png / jpg）, meta: "浙教版 选必 4 · 第二章 · 2.3 …", brand: "WickMind · 小灯"}。
只用 python-docx / python-pptx + PIL；字体写 Microsoft YaHei（比赛现场 Windows），别的机器由 Office / LibreOffice 替换。
"""

from __future__ import annotations

import io
import re
from pathlib import Path
from typing import Any

FONT = "Microsoft YaHei"
CODE_FONT = "Consolas"
BRAND = "WickMind · 小灯学习资料"

# 配色贴近前端 app/game.css 的 --g-*（kid 奶油 + 阳光黄 / 珊瑚 / 天蓝；teen 夜色玻璃 + 琥珀）
PALETTES: dict[str, dict[str, str]] = {
    "kid": {
        "bg": "FFF8EA", "panel": "FFFFFF", "line": "F1E6CC", "ink": "2B2340", "ink2": "6B6480",
        "accent": "FFC93C", "accent_d": "E9A100", "accent2": "FF7A6B", "accent3": "4FB3FF", "accent4": "5CC46B",
        "title_bg": "FFC93C", "title_fg": "2B2340", "cover_fg": "2B2340", "soft": "FFF1C7", "soft2": "E3F3FF",
    },
    "teen": {
        "bg": "0E1A24", "panel": "16283A", "line": "2A3E52", "ink": "EAF2F7", "ink2": "9DB3C2",
        "accent": "FFC870", "accent_d": "D9962B", "accent2": "6FD3C6", "accent3": "7FB8FF", "accent4": "9BE58A",
        "title_bg": "16283A", "title_fg": "FFC870", "cover_fg": "FFFFFF", "soft": "1D3346", "soft2": "1A2E40",
    },
}
# docx 永远是白纸（要打印），只取强调色
DOC_COLORS: dict[str, dict[str, str]] = {
    "kid": {"accent": "E9A100", "accent2": "FF7A6B", "head": "2B2340", "soft": "FFF4D6", "soft2": "EAF6FF", "line": "F1D58A", "gray": "8A8398"},
    "teen": {"accent": "1F5F8B", "accent2": "D9962B", "head": "13283A", "soft": "EEF4F9", "soft2": "FFF5E3", "line": "BFD3E3", "gray": "7D8A96"},
}


def _look(look: dict | None) -> dict:
    lk = dict(look or {})
    lk["style"] = lk.get("style") if lk.get("style") in PALETTES else "teen"
    return lk


def _image_bytes(path: str | Path | None, ratio: float | None = None, max_w: int = 1600) -> bytes | None:
    """图片 → JPEG 字节（python-docx / pptx 不认 webp）；ratio = 宽 / 高，给了就居中裁成这个比例。"""
    if not path:
        return None
    try:
        from PIL import Image

        im = Image.open(path).convert("RGB")
    except Exception:  # noqa: BLE001
        return None
    if ratio:
        w, h = im.size
        if w / h > ratio:
            nw = int(h * ratio)
            im = im.crop(((w - nw) // 2, 0, (w - nw) // 2 + nw, h))
        else:
            nh = int(w / ratio)
            top = max(0, int((h - nh) * 0.42))
            im = im.crop((0, top, w, top + nh))
    if im.size[0] > max_w:
        im = im.resize((max_w, int(im.size[1] * max_w / im.size[0])))
    buf = io.BytesIO()
    im.save(buf, "JPEG", quality=86)
    return buf.getvalue()


# ================================================================ PPTX
def _rgb(h: str):
    from pptx.dml.color import RGBColor

    return RGBColor.from_string(h)


def _set_font(run, size: float, color: str, bold: bool = False, font: str = FONT) -> None:
    from pptx.oxml.ns import qn
    from pptx.util import Pt

    f = run.font
    f.size = Pt(size)
    f.bold = bold
    f.color.rgb = _rgb(color)
    f.name = font
    rpr = run._r.get_or_add_rPr()
    for tag in ("a:ea", "a:cs"):
        el = rpr.find(qn(tag))
        if el is None:
            el = rpr.makeelement(qn(tag), {})
            rpr.append(el)
        el.set("typeface", font)


def _fill(shape, color: str, alpha: int | None = None) -> None:
    shape.fill.solid()
    shape.fill.fore_color.rgb = _rgb(color)
    if alpha is not None:  # 0～100 不透明度
        from pptx.oxml.ns import qn

        clr = shape.fill._xPr.find(qn("a:solidFill")).find(qn("a:srgbClr"))
        a = clr.makeelement(qn("a:alpha"), {"val": str(int(alpha * 1000))})
        clr.append(a)
    shape.line.fill.background()


def _rect(slide, x, y, w, h, color: str, *, rounded: bool = False, alpha: int | None = None, radius: float = 0.08):
    from pptx.enum.shapes import MSO_SHAPE

    shp = slide.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE if rounded else MSO_SHAPE.RECTANGLE, x, y, w, h)
    if rounded:
        shp.adjustments[0] = radius
    _fill(shp, color, alpha)
    shp.shadow.inherit = False
    return shp


def _text(slide, x, y, w, h, paras: list[tuple[str, float, str, bool]], *, anchor: str = "top", spacing: float = 1.15,
          align: str = "left", after: float = 6):
    """paras = [(文字, 字号, 颜色, 加粗)]。"""
    from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
    from pptx.util import Emu, Pt

    tb = slide.shapes.add_textbox(x, y, w, h)
    tf = tb.text_frame
    tf.word_wrap = True
    tf.margin_left = tf.margin_right = Emu(0)
    tf.margin_top = tf.margin_bottom = Emu(0)
    tf.vertical_anchor = {"top": MSO_ANCHOR.TOP, "middle": MSO_ANCHOR.MIDDLE, "bottom": MSO_ANCHOR.BOTTOM}[anchor]
    for i, (t, size, color, bold) in enumerate(paras):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        p.alignment = {"left": PP_ALIGN.LEFT, "center": PP_ALIGN.CENTER, "right": PP_ALIGN.RIGHT}[align]
        p.line_spacing = spacing
        p.space_after = Pt(after)
        r = p.add_run()
        r.text = t
        _set_font(r, size, color, bold)
    return tb


def _bullets(slide, x, y, w, h, items: list[str], size: float, pal: dict, dot_colors: list[str]):
    from pptx.util import Emu, Pt

    tb = slide.shapes.add_textbox(x, y, w, h)
    tf = tb.text_frame
    tf.word_wrap = True
    tf.margin_left = tf.margin_right = tf.margin_top = tf.margin_bottom = Emu(0)
    for i, t in enumerate(items):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        p.line_spacing = 1.18
        p.space_after = Pt(size * 0.75)
        r = p.add_run()
        r.text = "● "
        _set_font(r, size * 0.8, dot_colors[i % len(dot_colors)], True)
        r2 = p.add_run()
        r2.text = t
        _set_font(r2, size, pal["ink"])
    return tb


def _lines(text: str, size_pt: float, width_emu: float) -> int:
    """估算一段中文在给定宽度里占几行（中文字宽 ≈ 字号，英文数字按半个字）。"""
    import math

    units = sum(0.55 if ord(ch) < 128 else 1.0 for ch in text)
    per_line = max(1.0, width_emu / 12700 / size_pt)
    return max(1, math.ceil(units / per_line))


def _bullet_cards(slide, E, x, y, w, h, items: list[str], base: float, pal: dict, dots: list[str], kid: bool, H) -> None:
    """要点做成一条条圆角卡片：左边彩色序号圆，文字垂直居中；卡片高度按条数均分（有上限），字号按最长一条能放下来定。"""
    from pptx.enum.shapes import MSO_SHAPE

    n = max(1, len(items))
    gap = H * 0.025
    card_h = min(H * 0.15, (h - gap * (n - 1)) / n)
    circle = min(card_h * 0.62, H * 0.075)
    text_w = w - circle - H * 0.09
    size = base
    while size > 15:
        need = max(_lines(t, size, text_w) for t in items) if items else 1
        if need * size * 1.3 * 12700 <= card_h * 0.86:
            break
        size -= 1
    for i, t in enumerate(items):
        cy = y + i * (card_h + gap)
        card = _rect(slide, E(x), E(cy), E(w), E(card_h), "FFFFFF" if kid else pal["panel"], rounded=True, radius=0.22 if kid else 0.12)
        if kid:
            card.line.color.rgb = _rgb(pal["line"])
            card.line.width = 19050
        c = slide.shapes.add_shape(MSO_SHAPE.OVAL, E(x + H * 0.03), E(cy + (card_h - circle) / 2), E(circle), E(circle))
        _fill(c, dots[i % len(dots)])
        _text(slide, E(x + H * 0.03), E(cy + (card_h - circle) / 2), E(circle), E(circle),
              [(str(i + 1), max(12, circle / 12700 * 0.5), "FFFFFF" if kid else pal["bg"], True)], anchor="middle", align="center", after=0)
        _text(slide, E(x + H * 0.06 + circle), E(cy), E(text_w), E(card_h), [(t, size, pal["ink"], False)],
              anchor="middle", spacing=1.2, after=0)


def _fit(texts: list[str], base: float, cap: int) -> float:
    """按总字数挑字号（python-pptx 不会自动缩字）。cap = base 字号下能放下的大约字数。"""
    n = sum(len(t) for t in texts) + 6 * len(texts)
    size = base
    while n > cap and size > base * 0.62:
        size -= 1
        cap = int(cap * (size + 1) ** 2 / size ** 2)
    return size


def build_pptx(cfg: dict, out_path, look: dict | None = None) -> int:
    """16:9 课件：封面（场景插画 + 标题）→ 每节一页（标题 / 要点 / 例子卡片 / 讲者备注）→ 结束页。返回页数。"""
    from pptx import Presentation
    from pptx.util import Emu, Pt

    lk = _look(look)
    pal = PALETTES[lk["style"]]
    kid = lk["style"] == "kid"
    prs = Presentation()
    W, H = 12192000, 6858000
    prs.slide_width, prs.slide_height = W, H
    blank = prs.slide_layouts[6]
    E = lambda v: Emu(int(v))  # noqa: E731
    dots = [pal["accent2"], pal["accent3"], pal["accent4"], pal["accent_d"]] if kid else [pal["accent"], pal["accent2"], pal["accent3"]]
    meta = str(lk.get("meta") or "")
    sections = cfg.get("sections") or []

    def bg(slide, color):
        f = slide.background.fill
        f.solid()
        f.fore_color.rgb = _rgb(color)

    # ---------------- 封面
    s = prs.slides.add_slide(blank)
    bg(s, pal["bg"])
    img = _image_bytes(lk.get("cover"), W / H)
    if img:
        s.shapes.add_picture(io.BytesIO(img), 0, 0, W, H)
        if kid:
            _rect(s, E(W * 0.04), E(H * 0.5), E(W * 0.6), E(H * 0.42), "FFFFFF", rounded=True, alpha=92, radius=0.12)
        else:
            _rect(s, 0, 0, E(W * 0.62), H, pal["bg"], alpha=84)
    if kid:
        bx, by, bw = W * 0.075, H * 0.555, W * 0.54
        _rect(s, E(bx), E(by - H * 0.075), E(W * 0.2), E(H * 0.06), pal["accent2"], rounded=True, radius=0.5)
        _text(s, E(bx + W * 0.012), E(by - H * 0.072), E(W * 0.18), E(H * 0.055),
              [(str(lk.get("tag") or "课件"), 14, "FFFFFF", True)], anchor="middle", align="center")
        _text(s, E(bx), E(by), E(bw), E(H * 0.2), [(cfg["title"], 36 if len(cfg["title"]) <= 16 else 30, pal["ink"], True)], anchor="top")
        _text(s, E(bx), E(by + H * 0.2), E(bw), E(H * 0.14),
              [(cfg.get("subtitle") or "", 16, pal["ink2"], False), (meta, 13, pal["accent_d"], True)], after=4)
    else:
        bx, bw = W * 0.06, W * 0.5
        _rect(s, E(bx), E(H * 0.3), E(W * 0.05), E(H * 0.012), pal["accent"])
        _text(s, E(bx), E(H * 0.18), E(bw), E(H * 0.1), [(str(lk.get("tag") or "课件"), 14, pal["accent"], True)], anchor="bottom")
        _text(s, E(bx), E(H * 0.34), E(bw), E(H * 0.3), [(cfg["title"], 38 if len(cfg["title"]) <= 14 else 32, pal["cover_fg"], True)])
        _text(s, E(bx), E(H * 0.64), E(bw), E(H * 0.2),
              [(cfg.get("subtitle") or "", 16, pal["ink2"], False), (meta, 13, pal["accent"], False)], after=6)
    _text(s, E(W * 0.06), E(H * 0.93), E(W * 0.5), E(H * 0.04), [(BRAND, 11, pal["ink2"] if not img or not kid else pal["ink2"], False)])

    # ---------------- 内容页
    total = len(sections)
    for k, sec in enumerate(sections, start=1):
        s = prs.slides.add_slide(blank)
        bg(s, pal["bg"])
        # 顶部标题带
        if kid:
            _rect(s, E(W * 0.04), E(H * 0.05), E(W * 0.92), E(H * 0.14), pal["title_bg"], rounded=True, radius=0.35)
            _rect(s, E(W * 0.055), E(H * 0.075), E(H * 0.09), E(H * 0.09), "FFFFFF", rounded=True, radius=0.5)
            _text(s, E(W * 0.055), E(H * 0.075), E(H * 0.09), E(H * 0.09), [(str(k), 20, pal["accent_d"], True)], anchor="middle", align="center")
            _text(s, E(W * 0.055 + H * 0.12), E(H * 0.05), E(W * 0.78), E(H * 0.14), [(sec["heading"], 28, pal["title_fg"], True)], anchor="middle")
        else:
            _rect(s, E(W * 0.05), E(H * 0.085), E(W * 0.006), E(H * 0.1), pal["accent"])
            _text(s, E(W * 0.07), E(H * 0.06), E(W * 0.8), E(H * 0.06), [(f"{k:02d} / {total:02d}", 12, pal["accent"], True)], anchor="bottom")
            _text(s, E(W * 0.07), E(H * 0.12), E(W * 0.86), E(H * 0.09), [(sec["heading"], 28, pal["ink"], True)], anchor="middle")
        bullets = [b for b in sec.get("bullets") or [] if b]
        ex = (sec.get("example") or "").strip()
        top, bottom = H * 0.265, H * 0.87
        side = bool(ex) or bool(img)
        lx, lw = W * 0.06, (W * 0.53 if side else W * 0.88)
        base = 26 if lk.get("tier") == "p1" else (24 if kid else 22)
        _bullet_cards(s, E, lx, top, lw, bottom - top, bullets, base, pal, dots, kid, H)
        if ex:
            cx, cw = W * 0.625, W * 0.315
            esize = 20 if kid else 18
            label = str(lk.get("example_label") or ("动手试一试" if kid else "例题 / 试一试"))
            lines = _lines(ex, esize, cw - W * 0.06)
            ch = min(bottom - top, max(H * 0.3, H * 0.1 + lines * esize * 1.45 * 12700))
            card_color = pal["soft"] if kid else pal["panel"]
            _rect(s, E(cx), E(top), E(cw), E(ch), card_color, rounded=True, radius=0.08)
            _rect(s, E(cx), E(top + H * 0.03), E(W * 0.008), E(ch - H * 0.06), pal["accent2"] if kid else pal["accent"], rounded=True, radius=0.5)
            _text(s, E(cx + W * 0.03), E(top + H * 0.035), E(cw - W * 0.055), E(ch - H * 0.06),
                  [(label, 15, pal["accent2"] if kid else pal["accent"], True), (ex, esize, pal["ink"], False)], after=8, spacing=1.25)
        elif img:
            px, pw, ph = W * 0.64, W * 0.3, H * 0.5
            pic = s.shapes.add_picture(io.BytesIO(img), E(px), E(top), E(pw), E(ph))
            from pptx.enum.shapes import MSO_SHAPE

            keep = (pw / ph) / (W / H)          # 原图（已裁成 16:9）里留下的宽度比例
            off = [0.5, 0.15, 0.85, 0.3, 0.7][k % 5] * (1 - keep)
            pic.crop_left, pic.crop_right = off, 1 - keep - off
            pic.auto_shape_type = MSO_SHAPE.ROUNDED_RECTANGLE
            pic.line.color.rgb = _rgb("FFFFFF" if kid else pal["line"])
            pic.line.width = Pt(6 if kid else 1)
        # 页脚
        foot = " · ".join(x for x in (meta, sec.get("ref") or "") if x)
        _text(s, E(W * 0.06), E(H * 0.92), E(W * 0.75), E(H * 0.04), [(foot, 10, pal["ink2"], False)])
        _text(s, E(W * 0.84), E(H * 0.92), E(W * 0.1), E(H * 0.04), [(f"{k + 1}", 10, pal["ink2"], False)], align="right")
        notes = "\n\n".join(
            x for x in (
                sec.get("body"),
                ex and sec.get("answer") and "参考答案：" + sec["answer"],
                sec.get("notes") and "提示：" + sec["notes"],
            ) if x
        )
        if notes:
            s.notes_slide.notes_text_frame.text = notes

    # ---------------- 结束页
    s = prs.slides.add_slide(blank)
    bg(s, pal["bg"])
    end = str(lk.get("end") or ("今天的学习完成啦！" if kid else "本课完"))
    _text(s, 0, E(H * 0.36), W, E(H * 0.14), [(end, 34, pal["accent_d"] if kid else pal["accent"], True)], anchor="middle", align="center")
    _text(s, 0, E(H * 0.52), W, E(H * 0.08), [(cfg["title"], 18, pal["ink2"], False)], anchor="middle", align="center")
    _text(s, 0, E(H * 0.9), W, E(H * 0.05), [(BRAND, 11, pal["ink2"], False)], align="center")
    prs.save(str(out_path))
    return len(prs.slides)


# ================================================================ DOCX
def _doc_base(look: dict | None):
    from docx import Document
    from docx.enum.section import WD_SECTION  # noqa: F401
    from docx.oxml.ns import qn
    from docx.shared import Cm, Pt, RGBColor

    lk = _look(look)
    col = DOC_COLORS[lk["style"]]
    doc = Document()
    sec = doc.sections[0]
    sec.page_width, sec.page_height = Cm(21), Cm(29.7)
    sec.left_margin = sec.right_margin = Cm(2.1)
    sec.top_margin, sec.bottom_margin = Cm(1.8), Cm(1.8)
    st = doc.styles["Normal"]
    st.font.name = FONT
    st.font.size = Pt(11)
    st.font.color.rgb = RGBColor.from_string("2F2F3A")
    st.element.rPr.rFonts.set(qn("w:eastAsia"), FONT)
    st.paragraph_format.space_after = Pt(4)
    st.paragraph_format.line_spacing = 1.35
    # 页脚：品牌 + 页码
    fp = sec.footer.paragraphs[0]
    r = fp.add_run(f"{BRAND}    {lk.get('meta') or ''}    第 ")
    _doc_gray(r, col, 8.5)
    _page_field(fp, col)
    r = fp.add_run(" 页")
    _doc_gray(r, col, 8.5)
    return doc, lk, col


def _doc_gray(run, col, size=9.5):
    from docx.shared import Pt, RGBColor

    run.font.size = Pt(size)
    run.font.color.rgb = RGBColor.from_string(col["gray"])


def _page_field(p, col):
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn

    run = p.add_run()
    _doc_gray(run, col, 8.5)
    for kind, text in (("begin", None), (None, "PAGE"), ("end", None)):
        if kind:
            el = OxmlElement("w:fldChar")
            el.set(qn("w:fldCharType"), kind)
        else:
            el = OxmlElement("w:instrText")
            el.set(qn("xml:space"), "preserve")
            el.text = text
        run._r.append(el)


def _shade(cell, color: str) -> None:
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn

    tcPr = cell._tc.get_or_add_tcPr()
    shd = OxmlElement("w:shd")
    shd.set(qn("w:val"), "clear")
    shd.set(qn("w:color"), "auto")
    shd.set(qn("w:fill"), color)
    tcPr.append(shd)


def _cell_borders(cell, color: str, left_only: bool = False, size: int = 18) -> None:
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn

    tcPr = cell._tc.get_or_add_tcPr()
    b = OxmlElement("w:tcBorders")
    for side in ("top", "left", "bottom", "right"):
        el = OxmlElement(f"w:{side}")
        if left_only and side != "left":
            el.set(qn("w:val"), "nil")
        else:
            el.set(qn("w:val"), "single")
            el.set(qn("w:sz"), str(size if side == "left" else 4))
            el.set(qn("w:color"), color)
        b.append(el)
    tcPr.append(b)


def _para_border_bottom(p, color: str, size: int = 8) -> None:
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn

    pPr = p._p.get_or_add_pPr()
    bdr = OxmlElement("w:pBdr")
    el = OxmlElement("w:bottom")
    el.set(qn("w:val"), "single")
    el.set(qn("w:sz"), str(size))
    el.set(qn("w:space"), "3")
    el.set(qn("w:color"), color)
    bdr.append(el)
    pPr.append(bdr)


def _run(p, text: str, *, size: float | None = None, bold: bool = False, color: str | None = None, font: str | None = None):
    from docx.oxml.ns import qn
    from docx.shared import Pt, RGBColor

    r = p.add_run(text)
    if size:
        r.font.size = Pt(size)
    r.bold = bold
    if color:
        r.font.color.rgb = RGBColor.from_string(color)
    if font:
        r.font.name = font
        r._r.get_or_add_rPr().get_or_add_rFonts().set(qn("w:eastAsia"), FONT if font == CODE_FONT else font)
    return r


def _box(doc, col_fill: str, col_line: str, label: str, label_color: str, body: list[tuple[str, bool]] | str,
         code: str = "") -> None:
    """一格表格做的提示框：左侧色条 + 浅色底；body = 段落列表 [(文字, 加粗?)]。"""
    from docx.shared import Pt

    t = doc.add_table(rows=1, cols=1)
    t.autofit = True
    c = t.cell(0, 0)
    _shade(c, col_fill)
    _cell_borders(c, col_line, left_only=True, size=24)
    p = c.paragraphs[0]
    p.paragraph_format.space_after = Pt(2)
    _run(p, label, bold=True, color=label_color, size=10.5)
    paras = [(body, False)] if isinstance(body, str) else body
    for text, bold in paras:
        if not text:
            continue
        q = c.add_paragraph()
        q.paragraph_format.space_after = Pt(2)
        _run(q, text, bold=bold)
    if code:
        q = c.add_paragraph()
        lines = code.split("\n")
        for i, line in enumerate(lines):
            r = _run(q, line, font=CODE_FONT, size=9.5)
            if i < len(lines) - 1:
                r.add_break()
    doc.add_paragraph().paragraph_format.space_after = Pt(2)


def _doc_head(doc, lk, col, title: str, subtitle: str, tag: str) -> None:
    from docx.enum.text import WD_ALIGN_PARAGRAPH  # noqa: F401
    from docx.shared import Cm, Pt

    img = _image_bytes(lk.get("cover"), 16.8 / 4.2)
    if img:
        doc.add_picture(io.BytesIO(img), width=Cm(16.8))
        doc.paragraphs[-1].paragraph_format.space_after = Pt(8)
    p = doc.add_paragraph()
    p.paragraph_format.space_after = Pt(0)
    _run(p, f" {tag} ", size=10, bold=True, color="FFFFFF")
    _shade_run(p.runs[-1], col["accent2"] if lk["style"] == "kid" else col["accent"])
    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(6)
    p.paragraph_format.space_after = Pt(2)
    _run(p, title, size=22, bold=True, color=col["head"])
    if subtitle:
        p = doc.add_paragraph()
        _run(p, subtitle, size=11, color=col["gray"])
    if lk.get("meta"):
        p = doc.add_paragraph()
        _run(p, str(lk["meta"]), size=10, bold=True, color=col["accent"])
    _para_border_bottom(doc.paragraphs[-1], col["line"], 12)
    doc.add_paragraph().paragraph_format.space_after = Pt(0)


def _shade_run(run, color: str) -> None:
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn

    rPr = run._r.get_or_add_rPr()
    shd = OxmlElement("w:shd")
    shd.set(qn("w:val"), "clear")
    shd.set(qn("w:color"), "auto")
    shd.set(qn("w:fill"), color)
    rPr.append(shd)


_HEAD_NUM = re.compile(r"^\s*(?:[一二三四五六七八九十]+[、.．]|\d+[、.．]\s*|（[一二三四五六七八九十\d]+）)")


def _heading(doc, col, k: int, text: str) -> None:
    from docx.shared import Pt

    text = _HEAD_NUM.sub("", text).strip() or text

    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(12)
    p.paragraph_format.space_after = Pt(4)
    p.paragraph_format.keep_with_next = True
    _run(p, f"{k:02d}  ", size=15, bold=True, color=col["accent2"])
    _run(p, text, size=15, bold=True, color=col["head"])
    _para_border_bottom(p, col["line"], 6)


def _bullet(doc, col, text: str, mark: str = "●") -> None:
    from docx.shared import Cm, Pt

    p = doc.add_paragraph()
    pf = p.paragraph_format
    pf.left_indent = Cm(0.6)
    pf.first_line_indent = Cm(-0.45)
    pf.space_after = Pt(2)
    _run(p, mark + " ", size=8, color=col["accent"])
    _run(p, text)


def build_docx(cfg: dict, out_path, look: dict | None = None) -> None:
    """A4 讲义：插画横幅 + 标题 → 每节（编号标题 / 出处 / 正文 / 要点 / 例题框 / 提示框）。"""
    from docx.shared import Pt

    doc, lk, col = _doc_base(look)
    _doc_head(doc, lk, col, cfg["title"], cfg.get("subtitle") or "", str(lk.get("tag") or "讲义"))
    labels = lk.get("labels") or {}
    for k, sec in enumerate(cfg.get("sections") or [], start=1):
        _heading(doc, col, k, sec["heading"])
        if sec.get("ref"):
            p = doc.add_paragraph()
            _run(p, sec["ref"], size=9, color=col["gray"])
        if sec.get("body"):
            for para in str(sec["body"]).split("\n"):
                if para.strip():
                    doc.add_paragraph(para.strip())
        for b in sec.get("bullets") or []:
            _bullet(doc, col, b)
        if sec.get("example"):
            doc.add_paragraph().paragraph_format.space_after = Pt(0)
            body = [(sec["example"], False)]
            if sec.get("answer"):
                body.append((str(labels.get("answer") or "参考解答：") + sec["answer"], False))
            _box(doc, col["soft"], col["accent"], str(labels.get("example") or "例题"), col["accent"], body)
        elif sec.get("answer"):
            doc.add_paragraph().paragraph_format.space_after = Pt(0)
            _box(doc, col["soft"], col["accent"], str(labels.get("answer") or "参考解答：").rstrip("：:"), col["accent"], sec["answer"])
        if sec.get("notes"):
            if not (sec.get("example") or sec.get("answer")):
                doc.add_paragraph().paragraph_format.space_after = Pt(0)
            _box(doc, col["soft2"], col["accent2"], str(labels.get("notes") or "学习提示"), col["accent2"], sec["notes"])
    doc.save(str(out_path))


DIFF_CN = {1: "基础", 2: "中等", 3: "提高"}


def build_exercises_docx(cfg: dict, out_path, look: dict | None = None) -> None:
    """A4 习题 / 练习单：标题 + 班级姓名栏 → 题目（选项 / 代码 / 作答线）→ 分页 → 参考答案与解析。"""
    from docx.shared import Cm, Pt

    doc, lk, col = _doc_base(look)
    items = cfg["items"]
    lk2 = {**lk, "cover": None}
    _doc_head(doc, lk2, col, cfg["title"], cfg.get("subtitle") or "", str(lk.get("tag") or "习题"))
    p = doc.add_paragraph()
    _run(p, str(lk.get("name_line") or "班级 ____________    姓名 ____________    日期 ____________"), color=col["gray"])
    labels = lk.get("labels") or {}
    _heading(doc, col, 1, str(labels.get("part1") or "题目"))
    for k, it in enumerate(items, start=1):
        p = doc.add_paragraph()
        p.paragraph_format.space_before = Pt(8)
        p.paragraph_format.keep_with_next = True
        _run(p, f"{k}. ", bold=True, color=col["accent"])
        _run(p, f"［{it.get('type_label') or '练习'}·{DIFF_CN.get(it.get('difficulty'), '基础')}］", size=9, color=col["gray"])
        _run(p, " " + it["question"])
        for line in it.get("lines") or []:
            q = doc.add_paragraph()
            q.paragraph_format.left_indent = Cm(0.7)
            q.paragraph_format.space_after = Pt(1)
            _run(q, line)
        if it.get("code"):
            _box(doc, "F5F6F8", "C9CED6", "代码", col["gray"], [], code=it["code"])
        if not it.get("lines"):
            q = doc.add_paragraph()
            q.paragraph_format.left_indent = Cm(0.7)
            blank = int(it.get("blank_lines") or (1 if it.get("type_label") in ("判断题", "填空题") else 2))
            _run(q, "\n".join(["答：" + "_" * 46] + ["      " + "_" * 46] * (blank - 1)), color="B8B8C2")
    doc.add_page_break()
    _heading(doc, col, 2, str(labels.get("part2") or "参考答案与解析"))
    for k, it in enumerate(items, start=1):
        p = doc.add_paragraph()
        p.paragraph_format.space_before = Pt(6)
        _run(p, f"{k}. 答案：", bold=True, color=col["accent"])
        if "\n" in it["answer"]:
            _box(doc, "F5F6F8", "C9CED6", "参考代码", col["gray"], [], code=it["answer"])
        else:
            _run(p, it["answer"], bold=True)
        for label, key in (("解析", "explanation"), ("评分要点", "scoring")):
            if it.get(key):
                q = doc.add_paragraph()
                q.paragraph_format.left_indent = Cm(0.7)
                _run(q, f"{label}：", bold=True, color=col["head"])
                _run(q, it[key])
        src = "；".join(x for x in (it.get("ref"), it.get("source")) if x)
        if src:
            q = doc.add_paragraph()
            q.paragraph_format.left_indent = Cm(0.7)
            _run(q, f"出处：{src}", size=9, color=col["gray"])
    doc.save(str(out_path))


def build(kind: str, cfg: dict, out_path, look: dict | None = None) -> int | None:
    """按 kind 排版到 out_path；课件返回页数，其余 None。"""
    if kind == "slides":
        return build_pptx(cfg, out_path, look)
    if kind == "exercises":
        build_exercises_docx(cfg, out_path, look)
        return None
    build_docx(cfg, out_path, look)
    return None


__all__: list[Any] = ["build", "build_pptx", "build_docx", "build_exercises_docx", "PALETTES"]
