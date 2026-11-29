"""WickMind 决赛答辩 PPT v5 版式库（python-pptx）。

视觉：游戏版（frontend/src/app/game.css 的 --g-* token）——奶油底、墨色字、天空蓝 / 草绿 / 阳光黄 / 珊瑚红 / 浆果紫点缀；
圆角、粗字重、贴纸感（白边 + 向下的实色"厚度"阴影）。但 PPT 要克制：每页一个主视觉 + 一句主句 + 最多 3 条要点，
正文 ≥ 18 pt。封面 / 结尾用赛事模板的蓝色底图（决赛群答复："PPT 封面用附件里的"）。

坐标一律英寸（页面 13.333 × 7.5）。字体只用评委机器（Windows + Office / WPS）一定有的"微软雅黑"；
量字（估算换行、防溢出）用 build/_fonts/ 里从 Windows 拷来的 msyh.ttc / msyhbd.ttc，没有就退回 PingFang。

    from deck import *
    d = Deck()
    s, box = d.page("标题", no=2, accent="sky")
    text(s, box.x, box.y, 5, 1, "一句主句", size=22)
    d.save("out.pptx")

文字里两种轻量标记：**加粗墨色**、==强调==（珊瑚深色加粗）。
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

V5 = Path(__file__).resolve().parents[1]
ROOT = V5.parents[2]
ASSETS = V5.parent / "v4" / "assets"
CACHE = V5 / "build" / "_cache"
FONTS = V5 / "build" / "_fonts"
TEMPLATE = ROOT / "通知" / "附件1：各赛题PPT模版.pptx"

SLIDE_W, SLIDE_H = 40 / 3, 7.5
PAD = 0.6
CONTENT_TOP = 1.5
CONTENT_BOTTOM = SLIDE_H - 0.55

# ---------------------------------------------------------------- 颜色（与 frontend/src/app/game.css 同步）
C = {
    "ink": "2B2340", "ink2": "6B6480", "cream": "FFF8EA", "cream_line": "F1E6CC", "cream_shadow": "E3D7BB",
    "white": "FFFFFF",
    "sun": "FFC93C", "sun_d": "E9A100", "sun_soft": "FFF0C2",
    "sky": "4FB3FF", "sky_d": "1F7FCA", "sky_soft": "DFF1FF",
    "grass": "5CC46B", "grass_d": "3A9A49", "grass_soft": "E2F6E4",
    "coral": "FF7A6B", "coral_d": "D65A4C", "coral_soft": "FFE6E2",
    "berry": "B36BFF", "berry_d": "8446CC", "berry_soft": "F1E5FF",
    "wood": "8A5A2B",
    "night": "0E1A24", "night2": "9DB3C2", "amber": "D9962B", "amber_l": "FFC870",
    # 赛事蓝（封面 / 结尾，取自母版底图的标题色）
    "blue": "1D6DE6", "navy": "1E3A6B",
}

SANS = "微软雅黑"

_MEASURE_FILES = {
    False: [FONTS / "msyh.ttc", Path("/System/Library/Fonts/PingFang.ttc"), Path("C:/Windows/Fonts/msyh.ttc")],
    True: [FONTS / "msyhbd.ttc", Path("/System/Library/Fonts/PingFang.ttc"), Path("C:/Windows/Fonts/msyhbd.ttc")],
}
LINE_FACTOR = 1.32   # 微软雅黑在 PowerPoint「单倍行距」下的行高 / 字号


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
        lw = (self.w - gap) * ratio
        return Box(self.x, self.y, lw, self.h), Box(self.x + lw + gap, self.y, self.w - lw - gap, self.h)

    def cols(self, n: int, gap: float = 0.3) -> list["Box"]:
        cw = (self.w - gap * (n - 1)) / n
        return [Box(self.x + i * (cw + gap), self.y, cw, self.h) for i in range(n)]


# ---------------------------------------------------------------- 量字
_font_cache: dict = {}


def _pil_font(size: float, bold: bool):
    key = (bold, round(size * 4))
    if key not in _font_cache:
        for f in _MEASURE_FILES[bold]:
            if f.exists():
                _font_cache[key] = ImageFont.truetype(str(f), size=max(1, round(size * 4)), index=0)
                break
    return _font_cache[key]


def _strip_marks(s: str) -> str:
    return s.replace("**", "").replace("==", "")


def measure(text: str, size: float, width: float, bold: bool = False, line_spacing: float = 1.0) -> tuple[int, float]:
    """估算 text 在宽 width 英寸、字号 size 下的 (行数, 高度英寸)。CJK 逐字换行，西文按词；行首标点不单独起行（近似避头）。"""
    f = _pil_font(size, bold)
    maxw = width * 72 * 4 * 0.985
    lines = 0
    for para in _strip_marks(text).split("\n"):
        tokens = re.findall(r"[A-Za-z0-9_./:%+\-~≥≤×α·]+|\s|.", para) or [""]
        cur, n = "", 1
        for t in tokens:
            trial = cur + t
            if cur and f.getlength(trial) > maxw and t not in "，。、；：！？）」』”’":
                n += 1
                cur = t.lstrip()
            else:
                cur = trial
        lines += n
    return lines, lines * size * LINE_FACTOR * line_spacing / 72


def text_width(text: str, size: float, bold: bool = False) -> float:
    return _pil_font(size, bold).getlength(_strip_marks(text)) / (72 * 4)


# ---------------------------------------------------------------- XML 小工具
def _set_font(run, name: str = SANS) -> None:
    rPr = run._r.get_or_add_rPr()
    for tag in ("a:latin", "a:ea", "a:cs"):
        el = rPr.find(qn(tag))
        if el is None:
            el = etree.SubElement(rPr, qn(tag))
        el.set("typeface", name)
    fills = [e for e in rPr if e.tag == qn("a:solidFill")]
    for e in fills:
        rPr.remove(e)
        rPr.insert(0, e)


def _no_style(shape) -> None:
    st = shape._element.find(qn("p:style"))
    if st is not None:
        shape._element.remove(st)


def _shadow(shape, blur=0.12, dist=0.04, alpha=0.16, color="5A4630") -> None:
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
def _parse_marks(para: str) -> list[tuple[str, str]]:
    out, pos = [], 0
    for m in re.finditer(r"\*\*(.+?)\*\*|==(.+?)==", para):
        out.append((para[pos:m.start()], "n"))
        out.append((m.group(1) or m.group(2), "b" if m.group(1) else "g"))
        pos = m.end()
    out.append((para[pos:], "n"))
    return out


def text(slide, x, y, w, h, s: str, size: float = 18, bold: bool = False, color="ink", align: str = "left",
         anchor: str = "top", line_spacing: float = 1.0, space_after: float = 0, letter: float = 0,
         warn: bool = True, accent="coral_d"):
    """文本框。\\n 分段；**加粗**、==强调==（accent 色加粗）。"""
    tb = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
    tf = tb.text_frame
    tf.word_wrap = True
    tf.auto_size = MSO_AUTO_SIZE.NONE
    tf.margin_left = tf.margin_right = tf.margin_top = tf.margin_bottom = 0
    tf.vertical_anchor = {"top": MSO_ANCHOR.TOP, "middle": MSO_ANCHOR.MIDDLE, "bottom": MSO_ANCHOR.BOTTOM}[anchor]
    al = {"left": PP_ALIGN.LEFT, "center": PP_ALIGN.CENTER, "right": PP_ALIGN.RIGHT}[align]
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
            r.font.color.rgb = rgb(accent if kind == "g" else ("ink" if kind == "b" and color in ("ink", "ink2") else color))
            _set_font(r)
            if letter:
                r._r.get_or_add_rPr().set("spc", str(int(letter * 100)))
    if warn:
        _, need = measure(s, size, w, bold=bold, line_spacing=line_spacing)
        need += space_after / 72 * s.count("\n")
        if need > h + 0.02:
            print(f"[deck] 可能溢出：需要约 {need:.2f} in，框高 {h:.2f} in：{_strip_marks(s)[:24]}…")
    return tb


def shape(slide, kind, x, y, w, h, fill=None, line=None, line_w: float = 1.0):
    sh = slide.shapes.add_shape(kind, Inches(x), Inches(y), Inches(w), Inches(h))
    _no_style(sh)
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
    return sh


def rrect(slide, x, y, w, h, fill="white", line=None, radius: float = 0.16, line_w: float = 1.5, shadow: bool = False):
    sh = shape(slide, MSO_SHAPE.ROUNDED_RECTANGLE, x, y, w, h, fill, line, line_w)
    sh.adjustments[0] = min(0.5, radius / max(0.01, min(w, h)))
    if shadow:
        _shadow(sh)
    return sh


def card(slide, x, y, w, h, fill="white", line="cream_line", depth: float = 0.07, depth_color="cream_shadow",
         radius: float = 0.18, line_w: float = 1.5):
    """贴纸卡：白底 + 浅描边 + 向下的实色"厚度"（游戏版按钮 / 面板的 3D 感）。返回卡片 shape。"""
    if depth:
        rrect(slide, x, y + depth, w, h, fill=depth_color, radius=radius)
    return rrect(slide, x, y, w, h, fill=fill, line=line, radius=radius, line_w=line_w)


def circle(slide, cx, cy, d, fill, line=None, line_w: float = 2.0):
    return shape(slide, MSO_SHAPE.OVAL, cx - d / 2, cy - d / 2, d, d, fill, line, line_w)


def badge(slide, cx, cy, label: str, fill="coral", d: float = 0.46, size: float = 18, color="white"):
    """圆形数字徽章（白边 + 小投影），用来在截图上标位置，与左侧要点编号对应。"""
    c = circle(slide, cx, cy, d, fill, line="white", line_w=2.5)
    _shadow(c, blur=0.08, dist=0.03, alpha=0.3, color="000000")
    tf = c.text_frame
    tf.margin_left = tf.margin_right = tf.margin_top = tf.margin_bottom = 0
    tf.vertical_anchor = MSO_ANCHOR.MIDDLE
    tf.word_wrap = False
    p = tf.paragraphs[0]
    p.alignment = PP_ALIGN.CENTER
    r = p.add_run()
    r.text = label
    r.font.size = Pt(size)
    r.font.bold = True
    r.font.color.rgb = rgb(color)
    _set_font(r)
    return c


def pill(slide, x, y, s: str, color="ink", fill="sun", line: str | None = "white", size: float = 16,
         h: float | None = None, pad: float = 0.16, bold: bool = True, align: str = "left", depth: str | None = None,
         line_w: float = 2.0) -> float:
    """胶囊标签（游戏版 .g-pill）。align='right' 时 x 是右边缘，'center' 时 x 是中心。返回宽度。"""
    h = h or size / 72 * 1.75
    w = text_width(s, size, bold=bold) + pad * 2
    if align == "right":
        x = x - w
    elif align == "center":
        x = x - w / 2
    if depth:
        rrect(slide, x, y + 0.045, w, h, fill=depth, radius=h / 2)
    sh = rrect(slide, x, y, w, h, fill=fill, line=line, radius=h / 2, line_w=line_w)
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
    _set_font(r)
    return w


DOT_COLORS = ("sky", "grass", "sun_d", "coral", "berry")


def bullets(slide, x, y, w, items: Sequence[str | tuple[str, str]], size: float = 19, gap: float = 0.26,
            numbered: bool = False, colors: Sequence[str] = DOT_COLORS, detail_size: float | None = None,
            color="ink", line_spacing: float = 1.05) -> float:
    """要点列表（≤3 条）。前置彩色圆点（numbered=True 时是带数字的圆徽章，与截图上的徽章对应）。
    item = "一句话" 或 ("要点", "补充")。返回底部 y。"""
    if len(items) > 3:
        print(f"[deck] bullets 有 {len(items)} 条，规范是 ≤3")
    detail_size = detail_size or max(16, size - 3)
    indent = 0.48 if numbered else 0.34
    cy = y
    line_h = size * LINE_FACTOR * line_spacing / 72
    for i, it in enumerate(items):
        head, detail = (it, None) if isinstance(it, str) else it
        _, hh = measure(head, size, w - indent, line_spacing=line_spacing)
        col = colors[i % len(colors)]
        if numbered:
            badge(slide, x + 0.18, cy + line_h / 2 + 0.01, str(i + 1), fill=col, d=0.36, size=14)
        else:
            circle(slide, x + 0.09, cy + line_h / 2 + 0.01, 0.15, col)
        text(slide, x + indent, cy, w - indent, hh + 0.03, head, size=size, color=color, line_spacing=line_spacing)
        cy += hh
        if detail:
            cy += 0.04
            _, dh = measure(detail, detail_size, w - indent, line_spacing=1.08)
            text(slide, x + indent, cy, w - indent, dh + 0.03, detail, size=detail_size, color="ink2",
                 line_spacing=1.08)
            cy += dh
        cy += gap
    return cy - gap


def notes(slide, s: str) -> None:
    slide.notes_slide.notes_text_frame.text = s


def _prep_image(path: Path, box_w: float, box_h: float, fit: str, radius: float, focus=(0.5, 0.5),
                dpi: int = 220, pre_crop=None) -> tuple[Path, float, float]:
    im = Image.open(path)
    if pre_crop:
        l, t, r_, b = pre_crop
        im = im.crop((round(l * im.width), round(t * im.height), round(r_ * im.width), round(b * im.height)))
    iw, ih = im.size
    if fit == "cover":
        target = box_w / box_h
        if iw / ih > target:
            nw = round(ih * target)
            left = round((iw - nw) * focus[0])
            crop = (left, 0, left + nw, ih)
        else:
            nh = round(iw / target)
            top = round((ih - nh) * focus[1])
            crop = (0, top, iw, top + nh)
        dw, dh = box_w, box_h
    else:
        crop = None
        s = min(box_w / iw, box_h / ih)
        dw, dh = iw * s, ih * s
    key = hashlib.sha1(f"{path.resolve()}|{path.stat().st_mtime}|{crop}|{dw:.3f}|{dh:.3f}|{radius}|{dpi}|{pre_crop}"
                       .encode()).hexdigest()[:16]
    CACHE.mkdir(parents=True, exist_ok=True)
    out = CACHE / f"img-{key}.png"
    if not out.exists():
        im = im.convert("RGBA")
        if crop:
            im = im.crop(crop)
        tw, th = round(dw * dpi), round(dh * dpi)
        if im.width > tw:
            im = im.resize((tw, th), Image.LANCZOS)
        if radius > 0:
            rpx = round(radius * im.width / dw)
            mask = Image.new("L", (im.width * 3, im.height * 3), 0)
            ImageDraw.Draw(mask).rounded_rectangle((0, 0, mask.width - 1, mask.height - 1), rpx * 3, fill=255)
            mask = mask.resize(im.size, Image.LANCZOS)
            im.putalpha(ImageChops.darker(im.getchannel("A"), mask))
        im.save(out, optimize=True)
    return out, dw, dh


def image(slide, path, x, y, w: float | None = None, h: float | None = None, fit: str = "contain",
          radius: float = 0.14, frame: bool = True, border: float = 0.07, depth: float = 0.07,
          align: str = "center", valign: str = "middle", focus=(0.5, 0.5), crop=None, dpi: int = 220,
          frame_fill="white", depth_color="cream_shadow") -> Box:
    """放图片。frame=True：白色粗边圆角"照片贴纸"（border 宽）+ 向下实色厚度 depth。crop=(l,t,r,b) 比例先裁。
    返回外框 Box（含白边，不含厚度）。"""
    path = Path(path)
    iw, ih = Image.open(path).size
    if crop:
        iw, ih = iw * (crop[2] - crop[0]), ih * (crop[3] - crop[1])
    fp = border if frame else 0
    if w is None and h is None:
        raise ValueError("image 至少给 w 或 h")
    if w is None:
        w = (h - 2 * fp) * iw / ih + 2 * fp
    if h is None:
        h = (w - 2 * fp) * ih / iw + 2 * fp
    inner_w, inner_h = w - 2 * fp, h - 2 * fp
    src, dw, dh = _prep_image(path, inner_w, inner_h, fit, max(0.0, radius - fp * 0.6) if frame else radius,
                              focus, dpi, crop)
    ow, oh = dw + 2 * fp, dh + 2 * fp
    ox = x + {"left": 0, "center": (w - ow) / 2, "right": w - ow}[align]
    oy = y + {"top": 0, "middle": (h - oh) / 2, "bottom": h - oh}[valign]
    if frame:
        card(slide, ox, oy, ow, oh, fill=frame_fill, line=None, depth=depth, depth_color=depth_color, radius=radius)
    slide.shapes.add_picture(str(src), Inches(ox + fp), Inches(oy + fp), Inches(dw), Inches(dh))
    return Box(ox, oy, ow, oh)


def picture(slide, path, x, y, w: float | None = None, h: float | None = None):
    return slide.shapes.add_picture(str(path) if isinstance(path, Path) else path, Inches(x), Inches(y), Inches(w) if w else None,
                                    Inches(h) if h else None)


def mascot(slide, x, y, size: float = 0.6, state: str = "idle"):
    return picture(slide, ASSETS / f"mascot_{state}.png", x, y, w=size)


# ---------------------------------------------------------------- 整份文稿
class Deck:
    def __init__(self, template: Path = TEMPLATE, footer: str = "WickMind · 小灯"):
        self.prs = Presentation(str(template))
        self.footer = footer
        self._pagenum_runs: list = []
        self._blank = next(l for l in self.prs.slide_layouts if l.name == "空白")
        sld_ids = self.prs.slides._sldIdLst          # 去掉模板自带的 3 页（母版与版式保留）
        for sid in list(sld_ids):
            self.prs.part.drop_rel(sid.rId)
            sld_ids.remove(sid)

    def new(self):
        return self.prs.slides.add_slide(self._blank)

    @property
    def n(self) -> int:
        return len(self.prs.slides)

    def full_bg(self, slide, png: Path):
        pic = slide.shapes.add_picture(str(png), 0, 0, self.prs.slide_width, self.prs.slide_height)
        _send_to_back(slide, pic)
        return pic

    def logo(self, slide, x, y, w):
        return slide.shapes.add_picture(str(ASSETS / "logo.png"), Inches(x), Inches(y), Inches(w))

    def page(self, title: str, no: int | None = None, accent: str = "sky", bg: str = "cream") -> tuple:
        """游戏风内页骨架：奶油底；左上一枚彩色"页签"贴纸（页号）+ 粗体标题；右上赛事小 logo；底部页脚 + 页码。
        返回 (slide, 内容区 Box)。"""
        s = self.new()
        r = shape(s, MSO_SHAPE.RECTANGLE, 0, 0, SLIDE_W, SLIDE_H, fill=bg)
        _send_to_back(s, r)
        # 右上：赛事小 logo（原图 1508×668）
        lw = 1.12
        self.logo(s, SLIDE_W - PAD - lw + 0.04, 0.42, lw)
        # 页签贴纸
        tag = f"{no:02d}" if no else ""
        tx = PAD
        if tag:
            tw = 0.74
            rrect(s, PAD, 0.52 + 0.05, tw, 0.5, fill=f"{accent}_d", radius=0.14)
            t = rrect(s, PAD, 0.52, tw, 0.5, fill=accent, line="white", radius=0.14, line_w=2.5)
            tf = t.text_frame
            tf.margin_left = tf.margin_right = tf.margin_top = tf.margin_bottom = 0
            tf.vertical_anchor = MSO_ANCHOR.MIDDLE
            p = tf.paragraphs[0]
            p.alignment = PP_ALIGN.CENTER
            rr = p.add_run()
            rr.text = tag
            rr.font.size = Pt(20)
            rr.font.bold = True
            rr.font.color.rgb = rgb("white" if accent not in ("sun",) else "ink")
            _set_font(rr)
            tx = PAD + tw + 0.22
        text(s, tx, 0.47, SLIDE_W - tx - PAD - lw - 0.3, 0.62, title, size=30, bold=True, color="ink")
        # 页脚
        text(s, PAD, SLIDE_H - 0.42, 5, 0.26, self.footer, size=11, color="ink2", warn=False)
        tb = text(s, SLIDE_W - PAD - 1.4, SLIDE_H - 0.42, 1.4, 0.26, "00 / 00", size=11, color="ink2",
                  align="right", warn=False)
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


__all__ = ["Deck", "Box", "C", "SANS", "PAD", "SLIDE_W", "SLIDE_H", "CONTENT_TOP", "CONTENT_BOTTOM", "LINE_FACTOR",
           "text", "bullets", "picture", "mascot", "image", "card", "rrect", "shape", "circle", "badge", "pill",
           "notes", "measure", "text_width", "rgb", "ASSETS", "V5", "ROOT", "MSO_SHAPE"]
