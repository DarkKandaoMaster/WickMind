"""WickMind 决赛答辩 PPT v6（学术汇报版）构建脚本。

依据：提交材料/PPT/v6/spec.md；备注：提交材料/PPT/决赛讲稿-专业版-v3.md（## 01～## 12）。
用法（仓库根目录）：python 提交材料/PPT/v6/build/build_v6.py [--theme light|dark] [--variant text|pic] [--no-render]
--variant pic = 图文版（截图做主角，页 02～08、11 换版式）→ v6/WickMind-决赛答辩PPT-v6-图文.pptx，渲染图 _render_pic/。
产出：light（默认）→ v6/WickMind-决赛答辩PPT-v6.pptx，渲染图 v6/build/_render/；
      dark → v6/WickMind-决赛答辩PPT-v6-深色.pptx，渲染图 v6/build/_render_dark/（page-XX.png 与 montage.png）。
两版版式、文字、字号完全相同，只换内容页配色（THEMES）；封面与结尾都用赛事浅色底图，配色不变。
量字用 v4/build/_fonts 的微软雅黑（没有就退回冬青黑体）；渲染时把这两个字体放进临时 LibreOffice 配置目录，不装到系统。
"""
from __future__ import annotations

import argparse
import os
import re
import shutil
import subprocess
import sys
import tempfile
from io import BytesIO
from pathlib import Path

import segno
from lxml import etree
from PIL import Image, ImageFont
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_CONNECTOR, MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, MSO_AUTO_SIZE, PP_ALIGN
from pptx.oxml.ns import qn
from pptx.util import Emu, Inches, Pt

HERE = Path(__file__).resolve().parent
V6 = HERE.parent
PPT = V6.parent
ROOT = PPT.parents[1]
ASSETS = PPT / "v4" / "assets"
S4 = PPT / "v4" / "shots"
G = ROOT / "docs" / "决赛" / "截图-游戏版"
SPEECH = PPT / "决赛讲稿-专业版-v3.md"
OUT = V6 / "WickMind-决赛答辩PPT-v6.pptx"
RENDER = HERE / "_render"
FONTS = PPT / "v4" / "build" / "_fonts"
TMP = Path(os.environ.get("V6_TMP", "/private/tmp/claude-501/-Users-kandao-Release-WickMind/"
                          "6a6bc28c-00d4-4bd0-a07d-229e21df6f59/scratchpad/v6tmp"))

SW, SH = 13.333, 7.5
M = 0.6                      # 左右边距
CW = SW - 2 * M              # 内容宽
CY = 4.36                    # 内容区垂直中心（页头短线 1.46 与页脚线 7.15 之间）
FONT = "Microsoft YaHei"
URL = "https://47.97.245.232/"
TOTAL = 12

# 配色：内容页一律用下面的角色名，rgb() 在调用时按当前主题解析成色值
THEMES = {
    "light": {"bg": "FFFFFF", "text": "0F2747", "text2": "4A5568", "accent": "1F5FD1", "panel": "EEF3FC",
              "border": "D5DEEC"},
    "dark": {"bg": "0B1B33", "text": "FFFFFF", "text2": "B8C4D9", "accent": "4C8DFF", "panel": "132A4D",
             "border": "2A4472"},
}
C = dict(THEMES["light"])
NAVY, GRAY, BLUE, LIGHT, BORDER, BG = "text", "text2", "accent", "panel", "border", "bg"
WHITE = "FFFFFF"                              # 蓝底编号圆里的白字 / 白圈，两版相同
COVER_BLUE, COVER_NAVY = "1F5FD1", "0F2747"   # 封面、结尾在赛事浅色底图上，固定用浅色版的颜色
SAFETY = 1.10                # 量字余量


# ---------------------------------------------------------------- 量字
def _font(size, bold):
    reg, bd = FONTS / "msyh.ttc", FONTS / "msyhbd.ttc"
    path = (bd if bold else reg) if reg.exists() else Path("/System/Library/Fonts/Hiragino Sans GB.ttc")
    return ImageFont.truetype(str(path), int(size * 10), index=(1 if bold and not reg.exists() else 0))


_FC = {}


def width_in(s, size, bold=False):
    key = (size, bold)
    if key not in _FC:
        _FC[key] = _font(size, bold)
    return _FC[key].getlength(s) / (10 * 72)


def check(s, size, w, h=None, bold=False, footer=False, caption=False, sf=SAFETY):
    lo = 14 if footer else (18 if caption else 20)
    assert size >= lo, (s, size)
    lines = s.split("\n")
    for line in lines:
        need = width_in(line, size, bold) * sf
        assert need <= w + 1e-6, f"框宽不足：{line!r} 需 {need:.2f} in，框 {w:.2f} in"
    if h is not None:
        need = len(lines) * size * 1.25 / 72
        assert need <= h + 0.02, f"框高不足：{s!r} 需 {need:.2f} in，框 {h:.2f} in"


# ---------------------------------------------------------------- 小工具
def hexof(h):
    return C.get(h, h)


def rgb(h):
    return RGBColor.from_string(hexof(h))


def set_font(run, size, bold=False, color=NAVY):
    run.font.size = Pt(size)
    run.font.bold = bold
    run.font.color.rgb = rgb(color)
    rPr = run._r.get_or_add_rPr()
    for tag in ("a:latin", "a:ea", "a:cs"):
        el = rPr.find(qn(tag))
        if el is None:
            el = etree.SubElement(rPr, qn(tag))
        el.set("typeface", FONT)


def _fill_paras(tf, paras, align):
    """paras: [(text, size, bold, color), ...]"""
    for i, (s, size, bold, color) in enumerate(paras):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        p.alignment = {"l": PP_ALIGN.LEFT, "c": PP_ALIGN.CENTER, "r": PP_ALIGN.RIGHT}[align]
        r = p.add_run()
        r.text = s
        set_font(r, size, bold, color)
    return tf


def text(slide, x, y, w, h, s, size, bold=False, color=NAVY, align="l", anchor="m",
         footer=False, caption=False, space=0, sf=SAFETY, check_h=True):
    check(s, size, w, h if check_h else None, bold, footer, caption, sf=sf)
    tb = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
    tf = tb.text_frame
    tf.word_wrap = True
    tf.auto_size = MSO_AUTO_SIZE.NONE
    tf.margin_left = tf.margin_right = tf.margin_top = tf.margin_bottom = 0
    tf.vertical_anchor = {"t": MSO_ANCHOR.TOP, "m": MSO_ANCHOR.MIDDLE, "b": MSO_ANCHOR.BOTTOM}[anchor]
    _fill_paras(tf, [(line, size, bold, color) for line in s.split("\n")], align)
    if space:
        for p in tf.paragraphs[1:]:
            p.space_before = Pt(space)
    return tb


def _plain(sh):
    st = sh._element.find(qn("p:style"))
    if st is not None:
        sh._element.remove(st)


def rect(slide, x, y, w, h, fill=None, line=None, line_w=1.0, paras=None, align="c", kind=MSO_SHAPE.RECTANGLE,
         pad=0.1, space=0, sf=SAFETY):
    sh = slide.shapes.add_shape(kind, Inches(x), Inches(y), Inches(w), Inches(h))
    _plain(sh)
    if fill:
        sh.fill.solid()
        sh.fill.fore_color.rgb = rgb(fill)
    else:
        sh.fill.background()
    if line:
        sh.line.color.rgb = rgb(line)
        sh.line.width = Pt(line_w)
    else:
        sh.line.fill.background()
    if paras:
        for s, size, bold, _ in paras:
            check(s, size, w - 2 * pad, None, bold, sf=sf)
        need = sum(p[1] * 1.25 / 72 for p in paras) + space / 72 * (len(paras) - 1)
        assert need <= h + 0.02, f"框高不足：{paras}"
        tf = sh.text_frame
        tf.word_wrap = True
        tf.auto_size = MSO_AUTO_SIZE.NONE
        tf.margin_left = tf.margin_right = Inches(pad)
        tf.margin_top = tf.margin_bottom = 0
        tf.vertical_anchor = MSO_ANCHOR.MIDDLE
        _fill_paras(tf, paras, align)
        if space:
            for p in tf.paragraphs[1:]:
                p.space_before = Pt(space)
    return sh


def hline(slide, x, y, w, color=BORDER, weight=1.0):
    return line(slide, x, y, x + w, y, color, weight, arrow=None)


def vline(slide, x, y, h, color=BORDER, weight=1.0):
    return line(slide, x, y, x, y + h, color, weight, arrow=None)


def line(slide, x1, y1, x2, y2, color=BLUE, weight=2.0, arrow="end"):
    c = slide.shapes.add_connector(MSO_CONNECTOR.STRAIGHT, Inches(x1), Inches(y1), Inches(x2), Inches(y2))
    _plain(c)
    c.line.color.rgb = rgb(color)
    c.line.width = Pt(weight)
    ln = c.line._get_or_add_ln()
    if arrow in ("start", "both"):
        etree.SubElement(ln, qn("a:headEnd"), type="triangle", w="med", len="med")
    if arrow in ("end", "both"):
        etree.SubElement(ln, qn("a:tailEnd"), type="triangle", w="med", len="med")
    return c


def crop_size(path, crop):
    with Image.open(path) as im:
        x0, y0, x1, y1 = crop or (0, 0, 1, 1)
        return (x1 - x0) * im.width, (y1 - y0) * im.height


def load(path, crop=None):
    """读图并按归一化坐标裁切，返回 RGB 的 PIL 图。"""
    with Image.open(path) as im:
        im = im.convert("RGB")
        if crop:
            x0, y0, x1, y1 = crop
            im = im.crop((round(x0 * im.width), round(y0 * im.height), round(x1 * im.width), round(y1 * im.height)))
        return im


def place(slide, im, x, y, w=None, h=None, dpi=220):
    """把 PIL 图按原比例放到页面上（只给 w 或 h），加细边框。返回 (x, y, w, h)。"""
    if w is None:
        w = h * im.width / im.height
    elif h is None:
        h = w * im.height / im.width
    else:
        assert abs(w / h - im.width / im.height) < 0.01, "比例不符"
    tw = int(w * dpi)
    if im.width > tw:
        im = im.resize((tw, round(im.height * tw / im.width)), Image.Resampling.LANCZOS)
    buf = BytesIO()
    im.save(buf, "PNG", optimize=True)
    buf.seek(0)
    pic = slide.shapes.add_picture(buf, Inches(x), Inches(y), Inches(w), Inches(h))
    pic.line.color.rgb = rgb(BORDER)
    pic.line.width = Pt(1)
    return x, y, w, h


def shot(slide, path, x, y, w=None, h=None, crop=None, dpi=220):
    """按归一化坐标裁切，保持比例；只给 w 或 h，另一边按比例算。返回 (x, y, w, h)。"""
    return place(slide, load(path, crop), x, y, w, h, dpi)


def side_by_side(parts, gap_px=12):
    """多张图等高左右拼成一张（中间留白缝）。parts = [(path, crop), ...]"""
    ims = [load(p, c) for p, c in parts]
    hh = min(i.height for i in ims)
    ims = [i.resize((round(i.width * hh / i.height), hh), Image.Resampling.LANCZOS) for i in ims]
    out = Image.new("RGB", (sum(i.width for i in ims) + gap_px * (len(ims) - 1), hh), "#" + hexof(BG))
    x = 0
    for i in ims:
        out.paste(i, (x, 0))
        x += i.width + gap_px
    return out


def rich(slide, x, y, w, h, runs, align="l", anchor="m", sf=SAFETY):
    """一行多段不同字号 / 颜色的文字：runs = [(text, size, bold, color), ...]。"""
    need = sum(width_in(t, sz, b) for t, sz, b, _ in runs) * sf
    assert need <= w + 1e-6, f"框宽不足：{runs} 需 {need:.2f} in，框 {w:.2f} in"
    assert max(sz for _, sz, _, _ in runs) * 1.25 / 72 <= h + 0.02, ("框高不足", runs)
    for _, sz, _, _ in runs:
        assert sz >= 20, runs
    tb = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
    tf = tb.text_frame
    tf.word_wrap = True
    tf.auto_size = MSO_AUTO_SIZE.NONE
    tf.margin_left = tf.margin_right = tf.margin_top = tf.margin_bottom = 0
    tf.vertical_anchor = {"t": MSO_ANCHOR.TOP, "m": MSO_ANCHOR.MIDDLE, "b": MSO_ANCHOR.BOTTOM}[anchor]
    p = tf.paragraphs[0]
    p.alignment = {"l": PP_ALIGN.LEFT, "c": PP_ALIGN.CENTER, "r": PP_ALIGN.RIGHT}[align]
    for t, sz, b, col in runs:
        r = p.add_run()
        r.text = t
        set_font(r, sz, b, col)
    return tb


def picture(slide, path, x, y, w=None, h=None):
    return slide.shapes.add_picture(path if isinstance(path, BytesIO) else str(path), Inches(x), Inches(y),
                                    Inches(w) if w else None, Inches(h) if h else None)


def flow(slide, y, h, items, gap, x0=M, total=CW, box_w=None, pad=0.12):
    """横向流程：items = [[(text,size,bold,color), ...], ...]；框宽按文字量分配（或固定 box_w），整体在 total 内居中。"""
    n = len(items)
    if box_w is None:
        need = [max(width_in(s, sz, b) for s, sz, b, _ in paras) * SAFETY + 2 * pad + 0.08 for paras in items]
        free = total - gap * (n - 1) - sum(need)
        assert free >= -1e-6, ("流程放不下", free)
        widths = [v + free / n for v in need]
    else:
        widths = [box_w] * n
    span = sum(widths) + gap * (n - 1)
    x = x0 + (total - span) / 2
    boxes = []
    for i, paras in enumerate(items):
        rect(slide, x, y, widths[i], h, fill=LIGHT, line=BORDER, paras=paras, pad=pad, space=4)
        boxes.append((x, widths[i]))
        if i < n - 1:
            line(slide, x + widths[i] + 0.08, y + h / 2, x + widths[i] + gap - 0.08, y + h / 2)
        x += widths[i] + gap
    return boxes


def header(slide, n, label, title):
    text(slide, M, 0.38, 6, 0.36, label, 18, color=BLUE, caption=True)
    text(slide, M, 0.74, CW, 0.64, title, 36, bold=True)
    rect(slide, M, 1.46, 2.0, 0.04, fill=BLUE)
    hline(slide, M, SH - 0.35, CW)
    text(slide, M, SH - 0.31, 3, 0.26, "WickMind", 14, color=GRAY, footer=True)
    text(slide, SW - M - 3, SH - 0.31, 3, 0.26, f"{n} / {TOTAL}", 14, color=GRAY, align="r", footer=True)


def white_bg(slide):
    slide.background.fill.solid()
    slide.background.fill.fore_color.rgb = rgb(BG)


def P(s, size, bold=False, color=NAVY):
    return (s, size, bold, color)


# ---------------------------------------------------------------- 各页
def cover_bg(s):
    pic = s.shapes.add_picture(str(ASSETS / "cover_bg.png"), 0, 0, Inches(SW), Inches(SH))
    tree = s.shapes._spTree
    tree.remove(pic._element)
    tree.insert(2, pic._element)
    picture(s, ASSETS / "logo.png", 0.25, 0.29, w=2.42)


def page01(s):
    cover_bg(s)
    title = "WickMind"
    text(s, 1.19, 3.84, 4.2, 0.78, title, 44, bold=True, color=COVER_BLUE)
    # 小灯紧跟在标题后面（与标题同高居中）
    picture(s, ASSETS / "mascot_cheer.png", 1.19 + width_in(title, 44, True) + 0.15, 3.84 + (0.78 - 0.85) / 2, w=0.85)
    # 副标题一行，字底离模板分隔短线（y≈5.45）约 0.3 in
    text(s, 1.19, 4.60, 6.6, 0.56, "多模态人工智能通识课教学智能体", 28, bold=True, color=COVER_NAVY)
    text(s, 1.19, 5.65, 5.34, 0.45, "赛题编号 JBGS-2026-02", 20, color=COVER_NAVY)


def page12(s):
    cover_bg(s)
    text(s, 1.19, 3.92, 7.20, 0.77, "谢谢聆听，敬请批评指正", 38, bold=True, color=COVER_BLUE)
    tb = text(s, 1.19, 4.84, 6.98, 0.51, f"线上体验  {URL}", 24, bold=True, color=COVER_NAVY)
    tb.click_action.hyperlink.address = URL      # 整个文本框可点，文字保持深蓝
    qr = BytesIO()
    segno.make(URL, micro=False, error="m").save(qr, kind="png", scale=18, border=4)
    qr.seek(0)
    picture(s, qr, 1.19, 5.59, w=1.54)
    picture(s, ASSETS / "mascot_cheer.png", 2.88, 6.27, w=0.84)


def page02(s):
    cols = [("01", "学段跨度大", "小学重体验，高中重原理"),
            ("02", "教材版本多", "4 个学段，25 本教材"),
            ("03", "缺乏学习引导", "通用对话门槛高")]
    cw = CW / 3
    hn, g1, ht, g2, hl = 1.08, 0.25, 0.62, 0.35, 0.5
    H = hn + g1 + ht + g2 + hl
    top = CY - H / 2
    for i, (num, title, desc) in enumerate(cols):
        x = M + i * cw
        if i:
            vline(s, x, top - 0.1, H + 0.2)
        tx, tw = x, cw
        text(s, tx, top, tw, hn, num, 60, bold=True, color=BLUE, align="c")
        text(s, tx, top + hn + g1, tw, ht, title, 32, bold=True, align="c")
        text(s, tx, top + hn + g1 + ht + g2, tw, hl, desc, 24, color=GRAY, align="c")


def page03(s):
    fh, fg = 0.8, 0.45
    cap_h, cap_g = 0.36, 0.1
    H = 5.2
    top = CY - H / 2
    items = [[P(t, 24, True)] for t in ("选择学段", "选择教材", "单元地图", "课时场景", "课内提问")]
    flow(s, top, fh, items, gap=0.62, box_w=1.92)
    iy = top + fh + fg
    ih = H - fh - fg - cap_g - cap_h
    x, y, w, h = shot(s, S4 / "02-闯关地图-小学.png", M, iy, h=ih)
    text(s, M, y + h + cap_g, w, cap_h, "一个关卡 = 一节课", 18, color=GRAY, align="c", caption=True)
    rx = M + w + 0.7
    rw = SW - M - rx
    metrics = [("7", "本教材"), ("40", "张单元地图"), ("138", "节场景课")]
    rh = (ih + cap_g + cap_h) / 3
    for i, (num, unit) in enumerate(metrics):
        ry = iy + i * rh
        if i:
            hline(s, rx, ry, rw)
        text(s, rx, ry, 1.75, rh, num, 60, bold=True, color=BLUE, align="r")
        text(s, rx + 1.95, ry + 0.1, rw - 1.95, rh - 0.1, unit, 24, color=NAVY)


def _cell(cell, s, size, bold, color, fill, top_line, bottom_line, align="c"):
    tf = cell.text_frame
    tf.word_wrap = True
    p = tf.paragraphs[0]
    p.alignment = {"l": PP_ALIGN.LEFT, "c": PP_ALIGN.CENTER}[align]
    r = p.add_run()
    r.text = s
    set_font(r, size, bold, color)
    cell.margin_left = cell.margin_right = Inches(0.1)
    cell.margin_top = cell.margin_bottom = Inches(0.04)
    tcPr = cell._tc.get_or_add_tcPr()
    tcPr.set("anchor", "ctr")
    for child in list(tcPr):
        tcPr.remove(child)
    for tag, spec in (("a:lnL", None), ("a:lnR", None), ("a:lnT", top_line), ("a:lnB", bottom_line)):
        ln = etree.SubElement(tcPr, qn(tag))
        if spec is None:
            ln.set("w", "0")
            etree.SubElement(ln, qn("a:noFill"))
        else:
            ln.set("w", str(int(Pt(spec[1]))))
            sf = etree.SubElement(ln, qn("a:solidFill"))
            etree.SubElement(sf, qn("a:srgbClr"), val=hexof(spec[0]))
    sf = etree.SubElement(tcPr, qn("a:solidFill"))
    etree.SubElement(sf, qn("a:srgbClr"), val=hexof(fill))


def page04(s):
    rows = [("学段", "知识点", "回答上限", "课时步骤"),
            ("小学低年级", "9", "200 字", "听故事 → 小练习 → 小结"),
            ("小学高年级", "28", "400 字", "讲解 → 动画 → 练习 → 小结"),
            ("初中", "47", "700 字", "讲解 → 动画 → 练习 → 小结"),
            ("高中", "54", "1200 字", "讲解 → 编程 → 练习 → 小结")]
    sizes = (22, 22, 22, 20)               # 课时步骤列 20 pt，省出宽度给右侧截图
    widths = []
    for c in range(4):
        need = max(width_in(r[c], sizes[c], i == 0) for i, r in enumerate(rows)) * 1.04 + 0.26
        widths.append(need)
    tw = sum(widths)
    rh = 0.78
    th = rh * len(rows)
    # 右侧两张图
    gap_lr = 0.4
    iw = CW - tw - gap_lr
    crops = [(S4 / "03-场景课-小学.png", (.10, 0, .94, 1), "小学：冒泡排序"),
             (S4 / "04-场景课-高中.png", (.09, 0, .93, 1), "高中：决策树")]
    cap_h, cap_g, mid = 0.32, 0.05, 0.22
    ihs = [iw * crop_size(p, c)[1] / crop_size(p, c)[0] for p, c, _ in crops]
    H = sum(ihs) + 2 * (cap_g + cap_h) + mid
    if H > 5.3:
        scale = (5.3 - 2 * (cap_g + cap_h) - mid) / sum(ihs)
        iw *= scale
        ihs = [v * scale for v in ihs]
        H = 5.3
        extra = (CW - tw - gap_lr - iw)
        widths = [w + extra / 4 for w in widths]
        tw = sum(widths)
    top = CY - H / 2
    gf = s.shapes.add_table(len(rows), 4, Inches(M), Inches(CY - th / 2), Inches(tw), Inches(th))
    tbl = gf.table
    tblPr = gf._element.graphic.graphicData.tbl.tblPr
    tblPr.set("firstRow", "0")
    tblPr.set("bandRow", "0")
    sid = tblPr.find(qn("a:tableStyleId"))
    if sid is not None:
        sid.text = "{2D5ABB26-0587-4C30-8999-92F81FD0307C}"
    for c, w in enumerate(widths):
        tbl.columns[c].width = Inches(w)
    for r in range(len(rows)):
        tbl.rows[r].height = Inches(rh)
        for c in range(4):
            head = r == 0
            _cell(tbl.cell(r, c), rows[r][c], sizes[c], head, NAVY, LIGHT if head else BG,
                  (BLUE, 1.5) if head else None,
                  (BLUE, 1.5) if (r == len(rows) - 1 or head) else (BORDER, 1.0))
    x = M + tw + gap_lr
    y = top
    for (p, c, cap), ih in zip(crops, ihs):
        shot(s, p, x, y, w=iw, crop=c)
        text(s, x, y + ih + cap_g, iw, cap_h, cap, 18, color=GRAY, align="c", caption=True)
        y += ih + cap_g + cap_h + mid


def badge_num(s, cx, cy, n, d=0.5, ring=WHITE):
    rect(s, cx - d / 2, cy - d / 2, d, d, fill=BLUE, line=ring, line_w=2.0, kind=MSO_SHAPE.OVAL,
         paras=[P(str(n), 22, True, WHITE)], pad=0)


def page05(s):
    iw = CW * 0.60
    path = S4 / "03-场景课-小学.png"
    cw_, ch_ = crop_size(path, None)
    ih = iw * ch_ / cw_
    top = CY - ih / 2
    shot(s, path, M, top, w=iw)
    for n, (fx, fy) in enumerate([(0.12, 0.165), (0.447, 0.80), (0.953, 0.135)], 1):
        badge_num(s, M + fx * iw, top + fy * ih, n)
    items = [("场景入口", "讲解、动画、活动"), ("语音引导", "配音与字幕"), ("完成激励", "完成活动，点亮关卡")]
    rx = M + iw + 0.6
    rw = SW - M - rx
    ih_item = 1.05
    gap = (ih - 3 * ih_item) / 2
    for i, (t, d) in enumerate(items):
        y = top + i * (ih_item + gap)
        badge_num(s, rx + 0.25, y + 0.28, i + 1, ring=BG)
        text(s, rx + 0.7, y, rw - 0.7, 0.56, t, 28, bold=True)
        text(s, rx + 0.7, y + 0.6, rw - 0.7, 0.45, d, 22, color=GRAY)


def page06(s):
    cells = [("对话问答", "课内随时提问", G / "打字问小灯/02-小学-问小灯回答.png", (.15, .04, .83, .58)),
             ("讲解动画", "算法逐步计算生成", S4 / "08-看动画-小学新版.png", (.04, .02, .96, .89)),
             ("绘本", "配图与朗读", S4 / "09-听故事.png", (.18, .188, .82, .794)),
             ("练习", "即时反馈", S4 / "10-考考你-完整题面.png", (.02, .02, .98, .83)),
             ("编程", "服务端沙箱判题", G / "写代码/高中-决策树-3-提交通过.png", (.126, .346, .716, .904)),
             ("学习资料", "讲义、习题、课件", G / "学习资料/02-小学高年级-资料面板-讲义预览.png", (.16, .055, .83, .75))]
    gx, gy = 0.35, 0.32
    cw = (CW - 2 * gx) / 3
    nh, dh, g1 = 0.52, 0.42, 0.1
    max_aspect = max(crop_size(p, c)[0] / crop_size(p, c)[1] for _, _, p, c in cells)
    ih = min(cw / max_aspect, (5.3 - gy) / 2 - (g1 + nh + dh))
    rowh = ih + g1 + nh + dh
    top = CY - (2 * rowh + gy) / 2
    for k, (name, desc, p, c) in enumerate(cells):
        r, col = divmod(k, 3)
        x = M + col * (cw + gx)
        y = top + r * (rowh + gy)
        iw = ih * crop_size(p, c)[0] / crop_size(p, c)[1]
        shot(s, p, x + (cw - iw) / 2, y, h=ih, crop=c)
        text(s, x, y + ih + g1, cw, nh, name, 26, bold=True, align="c")
        text(s, x, y + ih + g1 + nh, cw, dh, desc, 20, color=GRAY, align="c")


def page07(s):
    H = 5.25
    top = CY - H / 2
    fh, fg = 0.8, 0.42
    items = [[P(t, 24, True)] for t in ("提问", "课时上下文", "召回与重排序", "阈值判定", "回答附出处")]
    flow(s, top, fh, items, gap=0.6)
    ly = top + fh + fg
    lh = H - fh - fg
    path, crop = S4 / "13-实时通话.png", (.26, .105, .76, .90)
    ih = lh * 0.82
    x, y, w, h = shot(s, path, M, ly + (lh - ih) / 2, h=ih, crop=crop)
    rx = M + w + 0.5
    rw = SW - M - rx
    cite = "浙教版 选必 4 · 2.4 决策树 · 第 58 页"
    bh, mg, mh, mascot = 1.45, 0.5, 1.08, 0.9
    G_ = mascot - 0.1 + bh + mg + mh
    by = ly + (lh - G_) / 2 + mascot - 0.1
    rect(s, rx, by, rw, bh, fill=LIGHT, line=BORDER,
         paras=[P("出处", 20, False, GRAY), P(cite, 28, True, NAVY)], align="l", pad=0.32, space=6)
    picture(s, ASSETS / "mascot_listening.png", rx + rw - 1.25, by - mascot + 0.1, w=mascot)
    my = by + bh + mg
    text(s, rx, my, 2.3, mh, "2.4 s", 60, bold=True, color=BLUE, align="l")
    text(s, rx + 2.4, my + 0.14, rw - 2.4, mh - 0.14, "通话接通（实测）", 24, color=NAVY)


def page08(s):
    gap = 0.45
    bws = [6.6, CW - gap - 6.6]
    bh = 4.3
    top = CY - bh / 2
    blocks = [
        ("掌握度更新", "m ← m + α · (x − m)", [("本课练习", "α 0.8"), ("练习 · 编程", "α 0.5"), ("小游戏 · 动画", "α ≤ 0.2")]),
        ("推荐下一关", None, [("属于当前教材", "+2"), ("薄弱点的先修", "+1.5"), ("已部分学习", "+1")]),
    ]
    for i, (title, formula, rows) in enumerate(blocks):
        bw = bws[i]
        x = M + (0 if i == 0 else bws[0] + gap)
        rect(s, x, top, bw, bh, fill=LIGHT, line=BORDER)
        th, fh, rh, g1, g2 = 0.58, 0.85, 0.6, 0.3, 0.3
        H = th + g1 + (fh + g2 if formula else 0) + rh * len(rows)
        y = top + (bh - H) / 2
        ix, iw = x + 0.4, bw - 0.8
        text(s, ix, y, iw, th, title, 28, bold=True)
        y += th + g1
        if formula:
            text(s, ix, y, iw, fh, formula, 40, color=NAVY, sf=1.06)
            y += fh + g2
        for j, (k, v) in enumerate(rows):
            if j:
                hline(s, ix, y, iw)
            text(s, ix, y, iw * 0.62, rh, k, 24, color=NAVY)
            text(s, ix + iw * 0.62, y, iw * 0.38, rh, v, 24, bold=True, color=BLUE, align="r")
            y += rh


def page09(s):
    lw = 1.8
    cx = M + lw + 0.25
    cwid = SW - M - cx
    h1, h2, ag, bg_, bh = 0.74, 1.2, 0.32, 0.16, 0.45
    H = h1 * 3 + h2 + ag * 3 + bg_ + bh
    y = CY - H / 2
    layers = []

    def label(y, h, t):
        rect(s, M, y, lw, h, fill=LIGHT, line=BORDER, paras=[P(t, 24, True)])

    # 交互层
    label(y, h1, "交互层")
    rect(s, cx, y, cwid, h1, line=BORDER, paras=[P("闯关地图 · 场景课 · 语音通话", 24)])
    layers.append((y, h1))
    y += h1 + ag
    # 编排层
    label(y, h2, "编排层")
    aw = 1.0
    bw = (cwid - aw) / 2
    rect(s, cx, y, bw, h2, line=BORDER, paras=[P("编排器", 24, True), P("按教学步骤开放工具", 24, False, GRAY)], space=4)
    rect(s, cx + bw + aw, y, bw, h2, line=BORDER, paras=[P("大模型", 24, True), P("作答或调用工具", 24, False, GRAY)],
         space=4)
    line(s, cx + bw + 0.12, y + h2 / 2, cx + bw + aw - 0.12, y + h2 / 2, arrow="both")
    orch_cx = cx + bw / 2
    layers.append((y, h2))
    y += h2 + ag
    # 工具层
    label(y, h1, "工具层")
    tg = 0.25
    tw = (cwid - 3 * tg) / 4
    for i, t in enumerate(("内容生成器", "教材检索", "代码判题", "语音")):
        rect(s, cx + i * (tw + tg), y, tw, h1, line=BORDER, paras=[P(t, 24)])
    layers.append((y, h1))
    y += h1 + ag
    # 内容层
    label(y, h1, "内容层")
    rect(s, cx, y, cwid, h1, line=BORDER, paras=[P("课程包：学段 · 教材 · 场景 · 题库 · 配音", 24)])
    layers.append((y, h1))
    y += h1 + bg_
    text(s, M, y, CW, bh, "新增学段、教材：只改课程包", 22, color=GRAY, align="c")
    # 层间箭头
    (y1, hh1), (y2, hh2), (y3, hh3), (y4, hh4) = layers
    line(s, orch_cx, y1 + hh1 + 0.04, orch_cx, y2 - 0.04)
    line(s, orch_cx, y2 + hh2 + 0.04, orch_cx, y3 - 0.04)
    mid = cx + 1.5 * tw + tg          # 教材检索 框中线
    line(s, mid, y4 - 0.04, mid, y3 + hh3 + 0.04)


def page10(s):
    fh, g1, nh, g2, mh, uh, g3, bh = 1.25, 0.12, 0.42, 0.42, 0.95, 0.42, 0.45, 0.78
    H = fh + g1 + nh + g2 + mh + uh + g3 + bh
    top = CY - H / 2
    items = [[P(a, 28, True), P(b, 20, False, GRAY)] for a, b in
             (("策划", "规则校验"), ("插画", "热区核对"), ("题库", "另一模型独立作答"), ("小游戏", "自动通关测试"),
              ("配音", "转写比对原文"))]
    flow(s, top, fh, items, gap=0.42, pad=0.08)
    y = top + fh + g1
    text(s, M, y, CW, nh, "机器审核 + 人工抽检", 20, color=GRAY, align="r")
    y += nh + g2
    metrics = [("138", "节场景课"), ("2137", "道练习题"), ("99", "道编程题"), ("42", "本绘本"), ("2054", "句配音")]
    cw = CW / 5
    for i, (n, u) in enumerate(metrics):
        x = M + i * cw
        text(s, x, y, cw, mh, n, 54, bold=True, color=BLUE, align="c")
        text(s, x, y + mh, cw, uh, u, 20, color=NAVY, align="c")
    y += mh + uh + g3
    rect(s, M, y, CW, bh, fill=LIGHT, line=BORDER, paras=[P("课上：预制内容直接读取，问答与通话实时调用模型", 24)])


def page11(s):
    cols = [("01", "教材主线", "按教材组织课时"), ("02", "可溯源答疑", "回答附教材出处"), ("03", "课前生成与审核", "课上直接可用")]
    cw = CW / 3
    hn, g1, ht, g2, hl = 1.08, 0.2, 0.6, 0.25, 0.5
    fg, fh = 0.75, 0.8
    H = hn + g1 + ht + g2 + hl + fg + fh
    top = CY - H / 2
    ch = hn + g1 + ht + g2 + hl
    for i, (num, title, desc) in enumerate(cols):
        x = M + i * cw
        if i:
            vline(s, x, top - 0.05, ch + 0.1)
        tx, tw = x + 0.1, cw - 0.2
        text(s, tx, top, tw, hn, num, 60, bold=True, color=BLUE, align="c")
        text(s, tx, top + hn + g1, tw, ht, title, 30, bold=True, align="c")
        text(s, tx, top + hn + g1 + ht + g2, tw, hl, desc, 24, color=GRAY, align="c")
    items = [[P(t, 24, True)] for t in ("进入课时", "完成活动", "更新掌握度", "推荐下一关")]
    flow(s, top + ch + fg, fh, items, gap=0.75, box_w=2.35)



# ---------------------------------------------------------------- 图文版（--variant pic）：截图做主角，文字放一侧，正文 ≥ 24 pt
SCENE_P, SCENE_H = S4 / "03-场景课-小学.png", S4 / "04-场景课-高中.png"


def _cols_with_shots(s, cols, ims, title_size, top_pad=0.0):
    """三列：上方截图（同高，按最宽的一张定高）+ 序号 + 小标题 + 一行。"""
    gx = 0.3
    cw = (CW - 2 * gx) / 3
    ih = min(cw / max(i.width / i.height for i in ims), 2.2)
    hn, g0, g1, ht, g2, hl = 1.08, 0.3, 0.12, 0.62, 0.22, 0.5
    H = ih + g0 + hn + g1 + ht + g2 + hl
    top = CY - H / 2 + top_pad
    for i, ((num, title, desc), im) in enumerate(zip(cols, ims)):
        x = M + i * (cw + gx)
        iw = ih * im.width / im.height
        place(s, im, x + (cw - iw) / 2, top, h=ih)
        y = top + ih + g0
        tx, tw = x - gx / 2, cw + gx      # 文字框伸进列缝（居中排，列间无竖线）
        text(s, tx, y, tw, hn, num, 60, bold=True, color=BLUE, align="c")
        text(s, tx, y + hn + g1, tw, ht, title, title_size, bold=True, align="c")
        text(s, tx, y + hn + g1 + ht + g2, tw, hl, desc, 24, color=GRAY, align="c")


def pic02(s):
    cols = [("01", "学段跨度大", "小学重体验，高中重原理"),
            ("02", "教材版本多", "4 个学段，25 本教材"),
            ("03", "缺乏学习引导", "通用对话门槛高")]
    ims = [side_by_side([(SCENE_P, (.02, 0, .58, 1)), (SCENE_H, (.02, 0, .58, 1))]),
           load(G / "动画与面板/07-面板-kid-换学段教材-1366.png", (.157, .435, .665, .909)),
           load(G / "打字问小灯/02-小学-问小灯回答.png", (.15, .04, .83, .58))]
    _cols_with_shots(s, cols, ims, 32)


def pic03(s):
    H = 5.3
    top = CY - H / 2
    fh, fg = 0.5, 0.18
    iw = CW * 0.67
    im = load(S4 / "02-闯关地图-小学.png")
    ih = min(iw * im.height / im.width, H - fh - fg)
    iw = ih * im.width / im.height
    steps = ("选择学段", "选择教材", "单元地图", "课时场景", "课内提问")
    runs = []
    for i, t in enumerate(steps):
        runs.append((t, 24, True, NAVY))
        if i < len(steps) - 1:
            runs.append(("  →  ", 24, True, BLUE))
    rich(s, M, top, CW, fh, runs, align="l")
    place(s, im, M, top + fh + fg, h=ih)
    rx = M + iw + 0.5
    rw = SW - M - rx
    metrics = [("7", "本教材"), ("40", "张单元地图"), ("138", "节场景课")]
    by = top + fh + fg
    rh = ih / 3
    for i, (num, unit) in enumerate(metrics):
        ry = by + i * rh
        blk = 0.96 + 0.46
        y0 = ry + (rh - blk) / 2
        text(s, rx, y0, rw, 0.96, num, 54, bold=True, color=BLUE, align="c")
        text(s, rx, y0 + 0.96, rw, 0.46, unit, 24, color=NAVY, align="c")


def pic04(s):
    gx = 0.45
    iw = (CW - gx) / 2
    crops = [(SCENE_P, (.10, 0, .94, 1), "小学：冒泡排序"), (SCENE_H, (.09, 0, .93, 1), "高中：决策树")]
    ims = [load(p, c) for p, c, _ in crops]
    cap_g, cap_h, mg, mh = 0.06, 0.36, 0.3, 0.72
    ih = max(i.height / i.width for i in ims) * iw
    if ih + cap_g + cap_h + mg + mh > 5.05:
        ih = 5.05 - (cap_g + cap_h + mg + mh)
    iw = min(ih * i.width / i.height for i in ims)
    H = ih + cap_g + cap_h + mg + mh
    top = CY - H / 2
    x0 = M + (CW - (2 * iw + gx)) / 2
    for k, (im, (_, _, cap)) in enumerate(zip(ims, crops)):
        x = x0 + k * (iw + gx)
        place(s, im, x, top, w=iw)
        text(s, x, top + ih + cap_g, iw, cap_h, cap, 18, color=GRAY, align="c", caption=True)
    y = top + ih + cap_g + cap_h + mg
    bx, bw = x0 - gx / 2, iw + gx          # 指标文字框以各自截图为中心，左右各伸半个列缝
    rich(s, bx, y, bw, mh, [("知识点  ", 24, False, NAVY), ("9 / 28 / 47 / 54", 36, True, BLUE)], align="c")
    rich(s, bx + iw + gx, y, bw, mh,
         [("回答上限  ", 24, False, NAVY), ("200 → 1200", 36, True, BLUE), (" 字", 24, False, NAVY)], align="c")


def pic05(s):
    items = [("场景入口", "讲解、动画、活动"), ("语音引导", "配音与字幕"), ("完成激励", "完成活动，点亮关卡")]
    tw = max(max(width_in(t, 28, True), width_in(d, 24)) for t, d in items) * SAFETY
    rw = tw + 0.62
    iw = CW - rw - 0.45
    path = S4 / "03-场景课-小学.png"
    im = load(path)
    ih = iw * im.height / im.width
    top = CY - ih / 2
    place(s, im, M, top, w=iw)
    for n, (fx, fy) in enumerate([(0.12, 0.165), (0.447, 0.80), (0.953, 0.135)], 1):
        badge_num(s, M + fx * iw, top + fy * ih, n)
    rx = SW - M - rw
    ih_item = 1.1
    gap = (ih - 3 * ih_item) / 2
    for i, (t, d) in enumerate(items):
        y = top + i * (ih_item + gap)
        badge_num(s, rx + 0.25, y + 0.28, i + 1, ring=BG)
        text(s, rx + 0.62, y, rw - 0.62, 0.56, t, 28, bold=True)
        text(s, rx + 0.62, y + 0.6, rw - 0.62, 0.5, d, 24, color=GRAY)


def pic06(s):
    cells = [("对话问答", G / "打字问小灯/02-小学-问小灯回答.png", (.15, .04, .83, .58)),
             ("讲解动画", S4 / "08-看动画-小学新版.png", (.04, .02, .96, .89)),
             ("绘本", S4 / "09-听故事.png", (.18, .188, .82, .794)),
             ("练习", S4 / "10-考考你-完整题面.png", (.02, .02, .98, .83)),
             ("编程", G / "写代码/高中-决策树-3-提交通过.png", (.126, .346, .716, .904)),
             ("学习资料", G / "学习资料/02-小学高年级-资料面板-讲义预览.png", (.16, .055, .83, .75))]
    gx, gy = 0.25, 0.3
    cw = (CW - 2 * gx) / 3
    nh, g1 = 0.55, 0.1
    ims = [load(p, c) for _, p, c in cells]
    ih = min(cw / max(i.width / i.height for i in ims), (5.3 - gy) / 2 - (g1 + nh))
    rowh = ih + g1 + nh
    top = CY - (2 * rowh + gy) / 2
    for k, ((name, _, _), im) in enumerate(zip(cells, ims)):
        r, col = divmod(k, 3)
        x = M + col * (cw + gx)
        y = top + r * (rowh + gy)
        iw = ih * im.width / im.height
        place(s, im, x + (cw - iw) / 2, y, h=ih)
        text(s, x, y + ih + g1, cw, nh, name, 26, bold=True, align="c")


def pic07(s):
    H = 5.3
    top = CY - H / 2
    im = load(S4 / "13-实时通话.png", (.26, .105, .76, .90))
    cite = "浙教版 选必 4 · 2.4 决策树 · 第 58 页"
    bw = width_in(cite, 24, True) * 1.15 + 0.5     # LibreOffice 中英混排会多出空隙，余量放大
    iw = min(CW - bw - 0.45, CW * 0.42)
    ih = iw * im.height / im.width
    if ih > H:
        ih = H
        iw = ih * im.width / im.height
    place(s, im, M, CY - ih / 2, w=iw)
    rx = SW - M - bw
    # 竖排流程
    steps = ("提问", "课时上下文", "召回与重排序", "阈值判定", "回答附出处")
    fw = max(width_in(t, 24, True) for t in steps) * SAFETY + 0.5
    fbh, fag = 0.56, 0.26
    bh = 1.2
    fh = len(steps) * fbh + (len(steps) - 1) * fag
    gap = H - fh - bh
    y = top
    for i, t in enumerate(steps):
        rect(s, rx, y, fw, fbh, fill=LIGHT, line=BORDER, paras=[P(t, 24, True)])
        if i < len(steps) - 1:
            line(s, rx + fw / 2, y + fbh + 0.03, rx + fw / 2, y + fbh + fag - 0.03)
        y += fbh + fag
    # 流程右侧：2.4 s 指标
    mx = rx + fw + 0.45
    mw = SW - M - mx
    my = top + fh / 2 - (1.08 + 0.5) / 2 - 0.3
    text(s, mx, my, mw, 1.08, "2.4 s", 60, bold=True, color=BLUE, align="c")
    text(s, mx, my + 1.08, mw, 0.5, "通话接通（实测）", 24, color=NAVY, align="c")
    # 出处框 + 小灯
    by = top + fh + gap
    rect(s, rx, by, bw, bh, fill=LIGHT, line=BORDER,
         paras=[P("出处", 20, False, GRAY), P(cite, 24, True, NAVY)], align="l", pad=0.25, space=6, sf=1.15)
    mascot = 0.9
    picture(s, ASSETS / "mascot_listening.png", rx + bw - 1.15, by - mascot + 0.1, w=mascot)


def pic08(s):
    formula = "m ← m + α · (x − m)"
    rw = width_in(formula, 36) * 1.06 + 0.05
    iw = CW - rw - 0.5
    im = load(S4 / "06-知识星图.png", (.28, .12, .99, .92))
    ih = iw * im.height / im.width
    if ih > 5.3:
        ih = 5.3
        iw = ih * im.width / im.height
        rw = CW - iw - 0.5
    place(s, im, M, CY - ih / 2, w=iw)
    rx = SW - M - rw
    rh = 0.5
    alpha = [("本课练习", "α 0.8"), ("练习 · 编程", "α 0.5"), ("小游戏 · 动画", "α ≤ 0.2")]
    rec = [("属于当前教材", "+2"), ("薄弱点的先修", "+1.5"), ("已部分学习", "+1")]
    fh, g1, gmid, th, g2 = 0.72, 0.12, 0.45, 0.56, 0.1
    H = fh + g1 + 3 * rh + gmid + th + g2 + 3 * rh
    y = CY - H / 2
    text(s, rx, y, rw, fh, formula, 36, color=NAVY, sf=1.06)
    y += fh + g1

    def rows(y, data):
        for j, (k, v) in enumerate(data):
            if j:
                hline(s, rx, y, rw)
            text(s, rx, y, rw * 0.62, rh, k, 24, color=NAVY)
            text(s, rx + rw * 0.62, y, rw * 0.38, rh, v, 24, bold=True, color=BLUE, align="r")
            y += rh
        return y

    y = rows(y, alpha)
    hline(s, rx, y + gmid / 2, rw, color=BLUE, weight=1.5)
    y += gmid
    text(s, rx, y, rw, th, "推荐下一关", 28, bold=True)
    y += th + g2
    rows(y, rec)


def pic11(s):
    cols = [("01", "教材主线", "按教材组织课时"), ("02", "可溯源答疑", "回答附教材出处"), ("03", "课前生成与审核", "课上直接可用")]
    ims = [load(S4 / "05-过关-小学.png", (.14, .21, .86, .78)),
           load(S4 / "13-实时通话.png", (.35, .14, .64, .62)),
           load(S4 / "20-游戏-排序交换.png", (.20, .17, .80, .78))]
    _cols_with_shots(s, cols, ims, 30)


PAGES = [
    (page01, None, None),
    (page02, "01 问题背景", "人工智能通识课教学面临三方面挑战"),
    (page03, "02 解决方案", "以教材为主线组织教学"),
    (page04, "02 解决方案", "统一课时结构，按学段参数化内容"),
    (page05, "02 解决方案", "场景课：入口、引导与激励"),
    (page06, "02 解决方案", "同一知识点，六种模态协同"),
    (page07, "03 关键技术", "检索增强答疑：回答附教材出处"),
    (page08, "03 关键技术", "以知识点为粒度建模掌握度"),
    (page09, "03 关键技术", "编排器按教学步骤调度工具"),
    (page10, "03 关键技术", "课前生成、多重校验、课上按需调用"),
    (page11, "04 创新总结", "创新点"),
    (page12, None, None),
]


def speech_sections():
    secs = {}
    cur = None
    for raw in SPEECH.read_text(encoding="utf-8").splitlines():
        m = re.match(r"^##\s+(\d{2})\b", raw)
        if m:
            cur = int(m.group(1))
            secs[cur] = []
        elif cur is not None:
            secs[cur].append(raw)
    out = {k: "\n".join(v).strip() for k, v in secs.items()}
    assert sorted(out) == list(range(1, TOTAL + 1)), sorted(out)
    return out


PIC = {2: pic02, 3: pic03, 4: pic04, 5: pic05, 6: pic06, 7: pic07, 8: pic08, 11: pic11}
VARIANT = "text"


def set_theme(name, variant="text"):
    """name：配色（light / dark）；variant：text = v6 原版，pic = 图文版（截图做主角）。"""
    global OUT, RENDER, VARIANT
    C.clear()
    C.update(THEMES[name])
    VARIANT = variant
    suffix = ("-图文" if variant == "pic" else "") + ("-深色" if name == "dark" else "")
    OUT = V6 / f"WickMind-决赛答辩PPT-v6{suffix}.pptx"
    RENDER = HERE / ("_render" + ("_pic" if variant == "pic" else "") + ("_dark" if name == "dark" else ""))


def build():
    prs = Presentation()
    prs.slide_width, prs.slide_height = Inches(SW), Inches(SH)
    blank = prs.slide_layouts[6]
    notes = speech_sections()
    for n, (fn, label, title) in enumerate(PAGES, 1):
        if VARIANT == "pic":
            fn = PIC.get(n, fn)
        s = prs.slides.add_slide(blank)
        if label:
            white_bg(s)
            header(s, n, label, title)
        fn(s)
        tf = s.notes_slide.notes_text_frame
        tf.text = notes[n]
        for p in tf.paragraphs:
            for r in p.runs:
                set_font(r, 14, False, "000000")
    cp = prs.core_properties
    for k in ("author", "last_modified_by", "subject", "keywords", "comments", "category", "content_status",
              "identifier", "language", "version"):
        setattr(cp, k, "")
    cp.title = "WickMind"
    cp.revision = 1
    prs.save(OUT)
    print("saved", OUT)


def render():
    TMP.mkdir(parents=True, exist_ok=True)
    prof = TMP / "lo_profile"
    fdir = prof / "user" / "fonts"
    fdir.mkdir(parents=True, exist_ok=True)
    for f in ("msyh.ttc", "msyhbd.ttc"):
        if (FONTS / f).exists() and not (fdir / f).exists():
            shutil.copy2(FONTS / f, fdir / f)
    pdf_dir = Path(tempfile.mkdtemp(prefix="pdf-", dir=TMP))
    subprocess.run(["soffice", f"-env:UserInstallation={prof.as_uri()}", "--headless", "--norestore",
                    "--convert-to", "pdf", "--outdir", str(pdf_dir), str(OUT)], check=True,
                   stdout=subprocess.DEVNULL)
    pdf = pdf_dir / (OUT.stem + ".pdf")
    assert pdf.exists(), pdf
    png_dir = Path(tempfile.mkdtemp(prefix="png-", dir=TMP))
    subprocess.run(["/opt/homebrew/bin/pdftoppm", "-r", "144", "-png", str(pdf), str(png_dir / "p")], check=True)
    RENDER.mkdir(parents=True, exist_ok=True)
    pages = sorted(png_dir.glob("p-*.png"))
    assert len(pages) == TOTAL, len(pages)
    w, h = 640, 360
    sheet = Image.new("RGB", (w * 3 + 32, h * 4 + 40), "#" + hexof(BORDER))
    for i, src in enumerate(pages):
        with Image.open(src) as im:
            im = im.convert("RGB")
            if im.width != 1920:
                im = im.resize((1920, round(im.height * 1920 / im.width)), Image.Resampling.LANCZOS)
            im.save(RENDER / f"page-{i + 1:02d}.png")
            sheet.paste(im.resize((w, h), Image.Resampling.LANCZOS), (8 + i % 3 * (w + 8), 8 + i // 3 * (h + 8)))
    sheet.save(RENDER / "montage.png")
    print("rendered", RENDER)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--theme", choices=sorted(THEMES), default="light")
    ap.add_argument("--variant", choices=("text", "pic"), default="text")
    ap.add_argument("--no-render", action="store_true")
    a = ap.parse_args()
    set_theme(a.theme, a.variant)
    build()
    if not a.no_render:
        render()
