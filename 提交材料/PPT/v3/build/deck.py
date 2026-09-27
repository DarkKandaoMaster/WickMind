"""WickMind 答辩 PPT v3 版式库（python-pptx）。

设计：封面 / 结尾 = 赛事母版的蓝色全幅图；内页 = 产品自己的「灯下书页」暖纸风格
（暖纸底 + 墨色字，暖光与学段色只作点缀），右上角赛事小 logo，右下角页码。

坐标一律英寸（页面 13.333 × 7.5）。字号：标题 28～32 / 主句 18～20 / 要点 14～16 /
说明 10～11 / 页脚 9 pt。字体只用评委机器一定有的：微软雅黑、宋体 / 华文中宋、Consolas。

    from deck import *
    d = Deck()
    d.cover("WickMind", "多模态 K12 人工智能通识课教学助手", "赛题 JBGS-2026-02")
    s, box = d.page("总体架构", kicker="02 · 系统设计")
    text(s, box.x, box.y, 5, 1, "一句主句", size=20)
    d.ending()
    d.save("out.pptx")

文字里可用两种轻量标记：**加粗墨色**、==暖光强调==（深暖光色、加粗）。
"""
from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Sequence

from lxml import etree
from PIL import Image, ImageChops, ImageDraw, ImageFont
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, MSO_AUTO_SIZE, PP_ALIGN
from pptx.oxml.ns import qn
from pptx.util import Inches, Pt

V3 = Path(__file__).resolve().parents[1]
ROOT = V3.parents[2]
ASSETS = V3 / "assets"
CACHE = V3 / "build" / "_cache"
TEMPLATE = ROOT / "通知" / "附件1：各赛题PPT模版.pptx"

SLIDE_W, SLIDE_H = 13.333, 7.5
PAD = 0.6                       # 页边距
CONTENT_TOP = 1.55              # 内容区顶（标题区以下）
CONTENT_BOTTOM = SLIDE_H - 0.62  # 内容区底（页脚以上）

# ---------------------------------------------------------------- 颜色（与 frontend/src/app/globals.css 同步）
C = {
    "paper": "F7F3EC", "desk": "ECE5D8", "card": "FFFDF8", "sidebar": "F1EBE1",
    "border": "E3DACB", "border_soft": "EAE3D6", "frame": "E5DCCB",
    "ink": "221E19", "ink2": "554C42", "muted": "6B6258", "faint": "9A9086",
    "glow": "F5AE39", "glow_inner": "FFE196", "glow_soft": "FFF1D6", "glow_deep": "B8741A",
    "p1": "EB7C33", "p1_deep": "943600", "p1_soft": "FFEFE0",
    "p2": "399D57", "p2_deep": "0B5D2A", "p2_soft": "E6FAE9",
    "p3": "0079B5", "p3_deep": "004D77", "p3_soft": "E5F6FF",
    "p4": "3C4253", "p4_deep": "232838", "p4_soft": "EEF0F6",
    "success": "2F8A4C", "danger": "B3372B",
    # 赛事蓝（封面 / 结尾用，取自母版底图的标题色）
    "blue": "1D6DE6", "navy": "1E3A6B",
}

SANS = "微软雅黑"
SERIF = "华文中宋"   # Office 中文版自带；若担心评委机器没有，改成 "宋体"
MONO = "Consolas"
TITLE_SERIF = True   # 内页标题是否用衬线（False = 微软雅黑 Bold）

# 量字用的本机字体文件（只用于估算换行，不嵌入）
_MEASURE_FONTS = {
    SANS: ("C:/Windows/Fonts/msyh.ttc", "C:/Windows/Fonts/msyhbd.ttc"),
    SERIF: ("C:/Windows/Fonts/STZHONGS.TTF", "C:/Windows/Fonts/STZHONGS.TTF"),
    "宋体": ("C:/Windows/Fonts/simsun.ttc", "C:/Windows/Fonts/simsun.ttc"),
    MONO: ("C:/Windows/Fonts/consola.ttf", "C:/Windows/Fonts/consolab.ttf"),
}
# 各字体在 PowerPoint「单倍行距」下的行高 / 字号
_LINE_FACTOR = {SANS: 1.32, SERIF: 1.25, "宋体": 1.15, MONO: 1.17}


def rgb(c: str | RGBColor) -> RGBColor:
    if isinstance(c, RGBColor):
        return c
    c = C.get(c, c).lstrip("#")
    return RGBColor.from_string(c.upper())


@dataclass
class Box:
    x: float
    y: float
    w: float
    h: float

    @property
    def r(self) -> float:
        return self.x + self.w

    @property
    def b(self) -> float:
        return self.y + self.h

    def split(self, ratio: float = 0.5, gap: float = 0.5) -> tuple["Box", "Box"]:
        """左右切两栏：左栏占 ratio（扣掉 gap 之后）。"""
        lw = (self.w - gap) * ratio
        return Box(self.x, self.y, lw, self.h), Box(self.x + lw + gap, self.y, self.w - lw - gap, self.h)

    def vsplit(self, ratio: float = 0.5, gap: float = 0.3) -> tuple["Box", "Box"]:
        th = (self.h - gap) * ratio
        return Box(self.x, self.y, self.w, th), Box(self.x, self.y + th + gap, self.w, self.h - th - gap)

    def cols(self, n: int, gap: float = 0.3) -> list["Box"]:
        cw = (self.w - gap * (n - 1)) / n
        return [Box(self.x + i * (cw + gap), self.y, cw, self.h) for i in range(n)]


# ---------------------------------------------------------------- 量字（估算换行与高度，用于防溢出）
_font_cache: dict = {}


def _pil_font(font: str, size: float, bold: bool):
    files = _MEASURE_FONTS.get(font, _MEASURE_FONTS[SANS])
    key = (files[1 if bold else 0], round(size * 4))
    if key not in _font_cache:
        _font_cache[key] = ImageFont.truetype(key[0], size=max(1, round(size * 4)))  # 4 px / pt，提高精度
    return _font_cache[key]


def _strip_marks(s: str) -> str:
    return s.replace("**", "").replace("==", "")


def measure(text: str, size: float, width: float, font: str = SANS, bold: bool = False,
            line_spacing: float = 1.0) -> tuple[int, float]:
    """估算 text 在宽 width 英寸、字号 size 下的 (行数, 高度英寸)。CJK 逐字换行，西文按词。"""
    f = _pil_font(font, size, bold)
    maxw = width * 72 * 4  # 4 px / pt
    lines = 0
    for para in _strip_marks(text).split("\n"):
        tokens = re.findall(r"[A-Za-z0-9_./:%+\-~≥≤×]+|\s|.", para) or [""]
        cur = ""
        n = 1
        for t in tokens:
            trial = cur + t
            if cur and f.getlength(trial) > maxw:
                n += 1
                cur = t.lstrip()
            else:
                cur = trial
        lines += n
    lf = _LINE_FACTOR.get(font, 1.3) * line_spacing
    return lines, lines * size * lf / 72


def text_width(text: str, size: float, font: str = SANS, bold: bool = False) -> float:
    """单行文字宽度（英寸）。"""
    return _pil_font(font, size, bold).getlength(_strip_marks(text)) / (72 * 4)


# ---------------------------------------------------------------- 底层 XML 小工具
def _set_font(run, name: str, latin: str | None = None) -> None:
    """同时写 latin / ea / cs，保证中文也用这个字体（python-pptx 默认只写 latin）。"""
    rPr = run._r.get_or_add_rPr()
    for tag in ("a:latin", "a:ea", "a:cs"):
        el = rPr.find(qn(tag))
        if el is None:
            el = etree.SubElement(rPr, qn(tag))
        el.set("typeface", (latin or name) if tag == "a:latin" else name)
    # a:latin/ea/cs 必须排在 solidFill 之后：重新排序
    fills = [e for e in rPr if e.tag in (qn("a:solidFill"),)]
    for e in fills:
        rPr.remove(e)
        rPr.insert(0, e)


def _no_style(shape) -> None:
    """去掉自选图形的主题 style（否则会带主题色描边 / 阴影 / 白字）。"""
    st = shape._element.find(qn("p:style"))
    if st is not None:
        shape._element.remove(st)


def _shadow(shape, blur=0.16, dist=0.035, alpha=0.13, color="5A4630") -> None:
    """很淡的柔和投影（正下方）。"""
    spPr = shape._element.spPr
    old = spPr.find(qn("a:effectLst"))
    if old is not None:
        spPr.remove(old)
    eff = etree.SubElement(spPr, qn("a:effectLst"))
    sh = etree.SubElement(eff, qn("a:outerShdw"), blurRad=str(int(Inches(blur))), dist=str(int(Inches(dist))),
                          dir="5400000", algn="t", rotWithShape="0")
    clr = etree.SubElement(sh, qn("a:srgbClr"), val=color)
    etree.SubElement(clr, qn("a:alpha"), val=str(int(alpha * 100000)))


def _send_to_back(slide, shape) -> None:
    tree = slide.shapes._spTree
    tree.remove(shape._element)
    tree.insert(2, shape._element)


# ---------------------------------------------------------------- 内容构件
def text(slide, x, y, w, h, s: str, size: float = 16, bold: bool = False, color="ink",
         font: str | None = None, align: str = "left", serif: bool = False, anchor: str = "top",
         line_spacing: float = 1.0, space_after: float = 0, letter: float = 0, warn: bool = True):
    """文本框。s 里的 \\n 分段；支持 **加粗** 与 ==暖光强调==。返回 shape。
    align: left/center/right；anchor: top/middle/bottom；letter: 字距（pt）。"""
    font = font or (SERIF if serif else SANS)
    tb = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
    tf = tb.text_frame
    tf.word_wrap = True
    tf.auto_size = MSO_AUTO_SIZE.NONE
    tf.margin_left = tf.margin_right = tf.margin_top = tf.margin_bottom = 0
    tf.vertical_anchor = {"top": MSO_ANCHOR.TOP, "middle": MSO_ANCHOR.MIDDLE, "bottom": MSO_ANCHOR.BOTTOM}[anchor]
    al = {"left": PP_ALIGN.LEFT, "center": PP_ALIGN.CENTER, "right": PP_ALIGN.RIGHT, "justify": PP_ALIGN.JUSTIFY}[align]
    for i, para in enumerate(s.split("\n")):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        p.alignment = al
        p.line_spacing = line_spacing
        if space_after:
            p.space_after = Pt(space_after)
        for seg, kind in _parse_marks(para):
            if not seg:
                continue
            r = p.add_run()
            r.text = seg
            r.font.size = Pt(size)
            r.font.bold = bold or kind in ("b", "g")
            r.font.color.rgb = rgb("glow_deep" if kind == "g" else ("ink" if kind == "b" else color))
            latin = MONO if font == MONO else None
            _set_font(r, font if font != MONO else SANS, latin=latin)
            if letter:
                r._r.get_or_add_rPr().set("spc", str(int(letter * 100)))
    if warn:
        _, need = measure(s, size, w, font=font, bold=bold, line_spacing=line_spacing)
        need += space_after / 72 * s.count("\n")
        if need > h + 0.02:
            print(f"[deck] 可能溢出：需要约 {need:.2f} in，框高 {h:.2f} in：{_strip_marks(s)[:24]}…")
    return tb


def _parse_marks(para: str) -> list[tuple[str, str]]:
    out, pos = [], 0
    for m in re.finditer(r"\*\*(.+?)\*\*|==(.+?)==", para):
        out.append((para[pos:m.start()], "n"))
        out.append((m.group(1) or m.group(2), "b" if m.group(1) else "g"))
        pos = m.end()
    out.append((para[pos:], "n"))
    return out


def dot(slide, cx, cy, d=0.12, color="glow"):
    """实心小圆点（圆心坐标）。"""
    sh = slide.shapes.add_shape(MSO_SHAPE.OVAL, Inches(cx - d / 2), Inches(cy - d / 2), Inches(d), Inches(d))
    _no_style(sh)
    sh.fill.solid()
    sh.fill.fore_color.rgb = rgb(color)
    sh.line.fill.background()
    return sh


def bullets(slide, x, y, w, items: Sequence[str | tuple[str, str]], size: float = 16, dot_color="glow",
            gap: float = 0.34, detail_size: float | None = None, color="ink", line_spacing: float = 1.05) -> float:
    """要点列表（建议 ≤3 条）。item = "一句话" 或 ("要点", "补充说明")。
    前置小圆点（暖光或学段色），条目间距 gap 英寸。返回列表底部 y。"""
    if len(items) > 4:
        print(f"[deck] bullets 有 {len(items)} 条，建议 ≤3")
    detail_size = detail_size or max(10.5, size - 3)
    indent = 0.3
    cy = y
    for it in items:
        head, detail = (it, None) if isinstance(it, str) else it
        _, hh = measure(head, size, w - indent, bold=False, line_spacing=line_spacing)
        line_h = size * _LINE_FACTOR[SANS] * line_spacing / 72
        dot(slide, x + 0.07, cy + line_h / 2 + 0.01, d=0.11, color=dot_color)
        text(slide, x + indent, cy, w - indent, hh + 0.02, head, size=size, color=color, line_spacing=line_spacing)
        cy += hh
        if detail:
            cy += 0.05
            _, dh = measure(detail, detail_size, w - indent, line_spacing=1.1)
            text(slide, x + indent, cy, w - indent, dh + 0.02, detail, size=detail_size, color="muted", line_spacing=1.1)
            cy += dh
        cy += gap
    return cy - gap


def bignum(slide, x, y, value: str, unit: str = "", label: str = "", w: float = 2.6, size: float = 48,
           color="ink", accent="glow", align: str = "left", sub: str = "") -> float:
    """大数字：顶上一截暖光短横 + 等宽大数字 + 小单位 + 标签（+ 更小的 sub 说明）。返回底部 y。"""
    ax = x if align == "left" else x + w / 2 - 0.2
    if accent:
        bar = slide.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, Inches(ax), Inches(y), Inches(0.4), Inches(0.06))
        _no_style(bar)
        bar.adjustments[0] = 0.5
        bar.fill.solid()
        bar.fill.fore_color.rgb = rgb(accent)
        bar.line.fill.background()
    ny = y + 0.18
    nh = size * 1.2 / 72
    tb = slide.shapes.add_textbox(Inches(x), Inches(ny), Inches(w), Inches(nh))
    tf = tb.text_frame
    tf.word_wrap = False
    tf.auto_size = MSO_AUTO_SIZE.NONE
    tf.margin_left = tf.margin_right = tf.margin_top = tf.margin_bottom = 0
    p = tf.paragraphs[0]
    p.alignment = PP_ALIGN.LEFT if align == "left" else PP_ALIGN.CENTER
    r = p.add_run()
    r.text = value
    r.font.size = Pt(size)
    r.font.bold = False
    r.font.color.rgb = rgb(color)
    _set_font(r, SANS, latin=MONO)
    if unit:
        r2 = p.add_run()
        r2.text = " " + unit
        r2.font.size = Pt(max(14, size * 0.42))
        r2.font.color.rgb = rgb("muted")
        _set_font(r2, SANS)
    if text_width(value, size, MONO) + text_width(" " + unit, max(14, size * 0.42)) > w + 0.02:
        print(f"[deck] bignum 可能超宽：{value} {unit}")
    cy = ny + nh + 0.06
    if label:
        text(slide, x, cy, w, 0.34, label, size=15, bold=True, color="ink", align=align)
        cy += 0.34
    if sub:
        _, sh = measure(sub, 11, w, line_spacing=1.1)
        text(slide, x, cy, w, sh + 0.02, sub, size=11, color="muted", align=align, line_spacing=1.1)
        cy += sh
    return cy


def card(slide, x, y, w, h, fill="card", line="frame", radius: float = 0.08, line_w: float = 0.75,
         shadow: bool = False, dash: bool = False):
    """纸片卡：圆角约 6 px（0.08 in）、1 px 细边；shadow=True 加很淡的投影。返回 shape。"""
    sh = slide.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, Inches(x), Inches(y), Inches(w), Inches(h))
    _no_style(sh)
    sh.adjustments[0] = min(0.5, radius / max(0.01, min(w, h)))
    if fill:
        sh.fill.solid()
        sh.fill.fore_color.rgb = rgb(fill)
    else:
        sh.fill.background()
    if line:
        sh.line.color.rgb = rgb(line)
        sh.line.width = Pt(line_w)
        if dash:
            from pptx.enum.dml import MSO_LINE
            sh.line.dash_style = MSO_LINE.DASH
    else:
        sh.line.fill.background()
    if shadow:
        _shadow(sh)
    sh.text_frame.text = ""
    return sh


def pill(slide, x, y, s: str, color="glow_deep", fill="glow_soft", line: str | None = None, size: float = 11,
         h: float = 0.3, pad: float = 0.14, bold: bool = False, align: str = "left") -> float:
    """小胶囊标签。align='right' 时 x 是右边缘。返回胶囊宽度。"""
    w = text_width(s, size, bold=bold) + pad * 2
    if align == "right":
        x = x - w
    sh = slide.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, Inches(x), Inches(y), Inches(w), Inches(h))
    _no_style(sh)
    sh.adjustments[0] = 0.5
    sh.fill.solid()
    sh.fill.fore_color.rgb = rgb(fill)
    if line:
        sh.line.color.rgb = rgb(line)
        sh.line.width = Pt(0.75)
    else:
        sh.line.fill.background()
    tf = sh.text_frame
    tf.margin_left = tf.margin_right = tf.margin_top = tf.margin_bottom = 0
    tf.vertical_anchor = MSO_ANCHOR.MIDDLE
    tf.word_wrap = False
    p = tf.paragraphs[0]
    p.alignment = PP_ALIGN.CENTER
    r = p.add_run()
    r.text = s
    r.font.size = Pt(size)
    r.font.bold = bold
    r.font.color.rgb = rgb(color)
    _set_font(r, SANS)
    return w


def caption(slide, x, y, w, s: str, align: str = "center", size: float = 10.5, color="muted"):
    """截图下的小字说明，如「初中 · 自由提问 · 真实生成」。"""
    return text(slide, x, y, w, 0.3, s, size=size, color=color, align=align)


def rule(slide, x, y, w, color="border", weight: float = 0.75):
    """细横线。"""
    ln = slide.shapes.add_connector(1, Inches(x), Inches(y), Inches(x + w), Inches(y))
    ln.line.color.rgb = rgb(color)
    ln.line.width = Pt(weight)
    return ln


def notes(slide, s: str) -> None:
    """讲者备注。"""
    slide.notes_slide.notes_text_frame.text = s


def _prep_image(path: Path, box_w: float, box_h: float, fit: str, radius: float, focus=(0.5, 0.5),
                dpi: int = 220, pre_crop=None) -> tuple[Path, float, float]:
    """按比例放进 box（contain）或裁满 box（cover）；按目标尺寸降采样到 dpi；可烤入圆角。
    返回 (处理后文件, 显示宽, 显示高)。"""
    im = Image.open(path)
    if pre_crop:  # 先按比例裁出感兴趣的区域（l, t, r, b ∈ 0～1）
        l, t, r_, b = pre_crop
        im = im.crop((round(l * im.width), round(t * im.height), round(r_ * im.width), round(b * im.height)))
    iw, ih = im.size
    if fit == "cover":
        target = box_w / box_h
        if iw / ih > target:           # 太宽：裁左右
            nw = round(ih * target)
            left = round((iw - nw) * focus[0])
            crop = (left, 0, left + nw, ih)
        else:                          # 太高：裁上下
            nh = round(iw / target)
            top = round((ih - nh) * focus[1])
            crop = (0, top, iw, top + nh)
        dw, dh = box_w, box_h
    else:
        crop = None
        s = min(box_w / iw, box_h / ih)
        dw, dh = iw * s, ih * s
    key = hashlib.sha1(f"{path.resolve()}|{path.stat().st_mtime}|{crop}|{dw:.3f}|{dh:.3f}|{radius}|{dpi}|{pre_crop}".encode()).hexdigest()[:16]
    CACHE.mkdir(parents=True, exist_ok=True)
    out = CACHE / f"{path.stem}-{key}.png"
    if not out.exists():
        im = im.convert("RGBA")
        if crop:
            im = im.crop(crop)
        tw, th = round(dw * dpi), round(dh * dpi)
        if im.width > tw:              # 只缩不放
            im = im.resize((tw, th), Image.LANCZOS)
        if radius > 0:
            rpx = round(radius * im.width / dw)
            mask = Image.new("L", (im.width * 3, im.height * 3), 0)   # 3× 超采样抗锯齿
            ImageDraw.Draw(mask).rounded_rectangle((0, 0, mask.width - 1, mask.height - 1), rpx * 3, fill=255)
            mask = mask.resize(im.size, Image.LANCZOS)
            im.putalpha(ImageChops.darker(im.getchannel("A"), mask))
        im.save(out, optimize=True)
    return out, dw, dh


def image(slide, path, x, y, w: float | None = None, h: float | None = None, fit: str = "contain",
          radius: float | bool = False, shadow: bool = True, frame: bool = True, pad: float = 0.1,
          align: str = "center", valign: str = "middle", focus=(0.5, 0.5), crop=None, dpi: int = 220) -> Box:
    """放图片。给 w/h 其一按比例；两者都给 = 目标框，fit='contain' 等比放进框（按 align=left/center/right、valign=top/middle/bottom 对齐），
    fit='cover' 按 focus 裁满框。frame=True：白纸 #FFFDF8 底 + 1px #E5DCCB 边 + 很淡阴影（纸面感），
    图片缩进 pad；radius=True 即 0.08 in 圆角。
    crop=(l, t, r, b)（0～1 比例）先裁出截图里要看的那块（如去掉侧边栏），再做上述放置。返回图片（含纸框）实际占位 Box。"""
    path = Path(path)
    rad = 0.08 if radius is True else float(radius or 0)
    iw, ih = Image.open(path).size
    if crop:
        iw, ih = iw * (crop[2] - crop[0]), ih * (crop[3] - crop[1])
    fp = pad if frame else 0
    if w is None and h is None:
        raise ValueError("image 至少给 w 或 h")
    if w is None:
        w = (h - 2 * fp) * iw / ih + 2 * fp
    if h is None:
        h = (w - 2 * fp) * ih / iw + 2 * fp
    inner_w, inner_h = w - 2 * fp, h - 2 * fp
    src, dw, dh = _prep_image(path, inner_w, inner_h, fit, max(0.0, rad - fp * 0.5) if frame else rad, focus, dpi, crop)
    ow, oh = dw + 2 * fp, dh + 2 * fp            # 实际外框
    ox = x + {"left": 0, "center": (w - ow) / 2, "right": w - ow}[align]
    oy = y + {"top": 0, "middle": (h - oh) / 2, "bottom": h - oh}[valign]
    if frame:
        card(slide, ox, oy, ow, oh, fill="card", line="frame", radius=max(rad, 0.06), shadow=shadow)
    pic = slide.shapes.add_picture(str(src), Inches(ox + fp), Inches(oy + fp), Inches(dw), Inches(dh))
    if shadow and not frame:
        _shadow(pic)
    return Box(ox, oy, ow, oh)


def picture(slide, path, x, y, w: float | None = None, h: float | None = None):
    """原样放一张图（小灯、图标等，不加纸框、不处理）。"""
    return slide.shapes.add_picture(str(path), Inches(x), Inches(y), Inches(w) if w else None, Inches(h) if h else None)


def mascot(slide, x, y, size: float = 0.6, profile: str = "p2"):
    """小灯（p1～p4 四种表情 / 底座色）。"""
    return picture(slide, ASSETS / f"mascot_{profile}.png", x, y, w=size)


# ---------------------------------------------------------------- 整份文稿
class Deck:
    def __init__(self, template: Path = TEMPLATE, footer: str = "WickMind · JBGS-2026-02"):
        self.prs = Presentation(str(template))
        self.footer = footer
        self._pagenum_runs: list = []
        self._blank = next(l for l in self.prs.slide_layouts if l.name == "空白")
        # 删掉模板自带的 3 页（母版与版式保留）
        sld_ids = self.prs.slides._sldIdLst
        for sid in list(sld_ids):
            self.prs.part.drop_rel(sid.rId)
            sld_ids.remove(sid)

    # ---- 基础
    def _new(self):
        return self.prs.slides.add_slide(self._blank)

    @property
    def n(self) -> int:
        return len(self.prs.slides)

    def _full_bg(self, slide, png: Path):
        pic = slide.shapes.add_picture(str(png), 0, 0, self.prs.slide_width, self.prs.slide_height)
        _send_to_back(slide, pic)
        return pic

    def _logo(self, slide, x, y, w):
        return slide.shapes.add_picture(str(ASSETS / "logo.png"), Inches(x), Inches(y), Inches(w))

    # ---- 封面 / 结尾（赛事母版蓝底，不放"队伍名"）
    def cover(self, title: str = "WickMind", subtitle: str = "", tagline: str = "", mascot: str | None = "p2"):
        """底图已印好「中国移动杯·第二届 / 浙江省大学生人工智能竞赛 / 揭榜挂帅赛报告」。
        标题放在"揭榜挂帅赛报告"条下方；底图 5.45 in 处那条短蓝线（原"队伍名"下划线）上方放 tagline。"""
        s = self._new()
        self._full_bg(s, ASSETS / "cover_bg.png")
        self._logo(s, 0.25, 0.29, 2.42)
        x = 1.19
        text(s, x, 4.02, 6.2, 0.8, title, size=44, bold=True, color="blue", font=SANS)
        if mascot:
            tw = text_width(title, 44, bold=True)
            s.shapes.add_picture(str(ASSETS / f"mascot_{mascot}.png"), Inches(x + tw + 0.12), Inches(4.08), Inches(0.62))
        if subtitle:
            text(s, x, 4.84, 7.0, 0.45, subtitle, size=20, color="navy", font=SANS)
        if tagline:
            text(s, x, 5.62, 7.0, 0.35, tagline, size=13, color="navy", font=SANS)
        return s

    def ending(self, title: str = "谢谢聆听，敬请指导", subtitle: str = "", tagline: str = "WickMind · JBGS-2026-02"):
        s = self._new()
        self._full_bg(s, ASSETS / "cover_bg.png")
        self._logo(s, 0.25, 0.29, 2.42)
        x = 1.19
        text(s, x, 4.02, 7.0, 0.8, title, size=36, bold=True, color="blue", font=SANS)
        if subtitle:
            text(s, x, 4.84, 7.0, 0.45, subtitle, size=18, color="navy", font=SANS)
        if tagline:
            text(s, x, 5.62, 7.0, 0.35, tagline, size=13, color="navy", font=SANS)
        return s

    # ---- 暖纸内页
    def page(self, title: str, kicker: str | None = None, footer: bool = True, bg: str = "paper") -> tuple:
        """暖纸内页骨架。返回 (slide, 内容区 Box)。
        kicker：标题上方一行小字（如「02 · 系统设计」），前面一个小火苗；没有 kicker 则火苗放在标题前。
        bg='desk' 用更深一点的桌面色（整页放一张大纸时用）。"""
        s = self._new()
        if bg == "paper":
            self._full_bg(s, ASSETS / "paper_bg.png")
        else:
            r = s.shapes.add_shape(MSO_SHAPE.RECTANGLE, 0, 0, self.prs.slide_width, self.prs.slide_height)
            _no_style(r)
            r.fill.solid()
            r.fill.fore_color.rgb = rgb(bg)
            r.line.fill.background()
            _send_to_back(s, r)
        # 右上角赛事小 logo（原图 1508×668）
        lw = 1.15
        self._logo(s, SLIDE_W - PAD - lw + 0.04, 0.42, lw)
        tfont = SERIF if TITLE_SERIF else SANS
        flame = str(ASSETS / "flame.png")
        if kicker:
            s.shapes.add_picture(flame, Inches(PAD), Inches(0.5), Inches(0.14))
            text(s, PAD + 0.22, 0.48, 7, 0.3, kicker, size=11, color="muted", letter=1)
            text(s, PAD, 0.8, 10.4, 0.62, title, size=28, bold=True, color="ink", font=tfont, warn=True)
        else:
            s.shapes.add_picture(flame, Inches(PAD), Inches(0.66), Inches(0.2))
            text(s, PAD + 0.34, 0.6, 10.1, 0.62, title, size=28, bold=True, color="ink", font=tfont)
        if footer:
            text(s, PAD, SLIDE_H - 0.42, 5, 0.22, self.footer, size=9, color="faint", letter=0.5)
        # 页码：总页数在 save() 时回填
        tb = text(s, SLIDE_W - PAD - 1.4, SLIDE_H - 0.42, 1.4, 0.22, "00 / 00", size=9, color="muted",
                  align="right", font=MONO)
        self._pagenum_runs.append((self.n, tb.text_frame.paragraphs[0].runs[0]))
        return s, Box(PAD, CONTENT_TOP, SLIDE_W - 2 * PAD, CONTENT_BOTTOM - CONTENT_TOP)

    def save(self, path) -> Path:
        total = self.n
        for idx, run in self._pagenum_runs:
            run.text = f"{idx:02d} / {total:02d}"
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        self.prs.save(str(path))
        print(f"[deck] 保存 {path}（{total} 页）")
        return path


__all__ = ["Deck", "Box", "C", "SANS", "SERIF", "MONO", "PAD", "SLIDE_W", "SLIDE_H", "CONTENT_TOP", "CONTENT_BOTTOM",
           "text", "bullets", "picture", "mascot", "bignum", "image", "card", "pill", "caption", "notes", "dot", "rule",
           "measure", "text_width", "rgb", "ASSETS", "V3", "ROOT"]
