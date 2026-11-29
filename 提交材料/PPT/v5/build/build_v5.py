"""从 v5/spec.md 构建答辩 PPT、讲稿和 PowerPoint 逐页预览。"""
from __future__ import annotations

import argparse
import re
import zipfile
from collections import defaultdict
from datetime import datetime
from io import BytesIO
from pathlib import Path

import segno
from lxml import etree
from PIL import Image
from win32com.client import DispatchEx

from deck import (
    ASSETS, ROOT, SANS, SLIDE_H, SLIDE_W, V5, Deck, MSO_SHAPE, _set_font, badge, card,
    circle, image, mascot, measure, notes, picture, rgb, rrect, shape, text, text_width,
)

OUT = V5 / "WickMind-决赛答辩PPT-v5.pptx"
RENDER = V5 / "build" / "_render_pptx"
AREA = SLIDE_W * SLIDE_H
MAX_PAGES = 12
ACCENTS = ("coral", "sky", "grass", "sun", "berry")
BAD = re.compile(r"大学|学院|学校|湖州|杭州|队伍名|队名|学号|指导教师|指导老师|Kandao|@\w", re.I)


def parse_spec():
    raw = (V5 / "spec.md").read_text(encoding="utf-8")
    headings = list(re.finditer(r"^## (\d{2}) (.+)$", raw, re.M))
    assert [int(m[1]) for m in headings] == list(range(1, MAX_PAGES + 1))
    pages = []
    for i, heading in enumerate(headings):
        end = headings[i + 1].start() if i + 1 < len(headings) else len(raw)
        fields = defaultdict(list)
        for key, value in re.findall(r"^- ([^：]+)：(.+)$", raw[heading.end():end], re.M):
            fields[key].append(value.strip())
        pages.append((heading[2], fields))
    return pages


def visible_chars(value):
    return len(re.sub(r"\s|==", "", value))


def spoken_chars(value):
    return len(re.findall(r"[一-鿿]|[A-Za-z0-9][A-Za-z0-9.\-]*", value))


def clock(seconds):
    minutes, seconds = divmod(seconds, 60)
    return f"{minutes}:{seconds:02d}"


class Slide:
    def __init__(self, deck, number, fields):
        self.slide = deck.new()
        self.number = number
        self.fields = fields
        self.words = 0
        self.visual_area = 0.0
        self.body = 2 <= number <= 11

    def get(self, key):
        value, = self.fields[key]
        return value

    def label(self, x, y, w, h, value, size=22, role="title", **kwargs):
        minimum = {"banner": 28, "title": 22, "diagram": 20, "detail": 18,
                   "callout": 20, "number": 36, "footer": 11}[role]
        assert size >= minimum, (self.number, value, size)
        if self.body and role != "footer":
            self.words += visible_chars(value)
            if role in ("banner", "detail"):
                assert visible_chars(value) <= (22 if role == "banner" else 18), (self.number, value)
        bold = kwargs.get("bold", True)
        lines = sum(measure(line, size, w, bold=bold)[0] for line in value.split("\n"))
        assert lines == value.count("\n") + 1, (self.number, "预计折行", value)
        assert measure(value, size, w, bold=bold)[1] <= h + .015, (self.number, "框太矮", value)
        assert x >= 0 and y >= 0 and x + w <= SLIDE_W + .001 and y + h <= SLIDE_H + .001
        tb = text(self.slide, x, y, w, h, value, size=size, anchor="middle", bold=kwargs.pop("bold", True), **kwargs)
        if role == "footer":
            tb.name = "页脚"
        return tb

    def photo(self, i, x, y, w, h, focus=(.5, .5)):
        path, _, crop = self.fields["图源"][i].partition(";")
        crop = tuple(map(float, crop.split(","))) if crop else None
        border = .045
        image(self.slide, ROOT / path.strip(), x, y, w=w, h=h, fit="cover",
              crop=crop, focus=focus, radius=.14, border=border, depth=.065, dpi=200)
        self.visual_area += (w - 2 * border) * (h - 2 * border)

    def banner(self, accent):
        s = self.slide
        s.background.fill.solid()
        s.background.fill.fore_color.rgb = rgb("cream")
        card(s, .38, .27, 12.57, .75, fill=f"{accent}_soft", line="white", depth=.055)
        rrect(s, .57, .43, .09, .42, fill=accent, radius=.04)
        self.label(.79, .30, 11.88, .68, self.get("主句"), 34, "banner",
                   accent="A25300" if accent == "sun" else f"{accent}_d", align="left")
        self.label(11.90, 7.22, 1.04, .24, f"{self.number:02d} / {MAX_PAGES}", 11,
                   "footer", color="ink2", align="right", bold=False)


def pair(line):
    return line.split("｜", 1)


def centered(p, x, y, w, h, value, size=22, role="title", **kwargs):
    return p.label(x, y, w, h, value, size, role, align="center", **kwargs)


def sticker(p, x, y, w, h, title, detail, accent):
    card(p.slide, x, y, w, h, fill=f"{accent}_soft", line="white", depth=.07)
    centered(p, x + .12, y + .11, w - .24, h * .44, title, 25)
    centered(p, x + .12, y + h * .55, w - .24, h * .34, detail, 18, "detail", color="ink2", bold=False)


def arrow(s, x, y, w, h=.25, kind=MSO_SHAPE.RIGHT_ARROW, color="cream_shadow"):
    shape(s, kind, x, y, w, h, color)


def page02(p):
    s = p.slide
    for i, (head, detail) in enumerate(map(pair, p.fields["卡片"])):
        x = .40 + i * 4.23
        accent = ACCENTS[i]
        card(s, x, 1.33, 4.07, 5.64, fill="white", line=f"{accent}_soft", depth=.08)
        if i == 0:
            p.photo(0, x + .12, 1.51, 3.83, 1.98, (.5, .40))
            p.photo(1, x + .12, 3.62, 3.83, 1.98, (.5, .40))
        elif i == 1:
            p.photo(2, x + .12, 1.51, 3.83, 1.26, (.5, .48))
            p.photo(3, x + .12, 2.90, 3.83, 2.70, (.5, .5))
        else:
            rrect(s, x + .12, 1.51, 3.83, 4.09, "grass_soft", radius=.16)
            rrect(s, x + 1.25, 1.91, 2.25, .53, "sun", radius=.16)
            centered(p, x + 1.27, 1.96, 2.21, .43, "怎么学？", 22)
            rrect(s, x + .40, 2.66, 3.24, 2.54, "white", radius=.19)
            for row, w in enumerate((2.50, 2.28, 2.58, 2.18, 2.49, 1.44)):
                rrect(s, x + .70, 3.01 + row * .31, w, .11, "cream_shadow", radius=.05)
        centered(p, x + .12, 5.83, 3.83, .51, head, 25)
        centered(p, x + .12, 6.45, 3.83, .36, detail, 18, "detail", color="ink2", bold=False)


def page03(p):
    p.photo(0, .37, 1.19, 9.40, 6.02, (.52, .5))
    for i, (head, detail) in enumerate(map(pair, p.fields["卡片"])):
        sticker(p, 9.91, 1.28 + i * 2.00, 3.04, 1.67, head, detail, ACCENTS[i])
        if i < 2:
            arrow(p.slide, 11.32, 3.03 + i * 2.0, .22, .20, MSO_SHAPE.DOWN_ARROW)


def page04(p):
    for i, name in enumerate(p.get("标签").split("｜")):
        x = .37 + i * 6.36
        p.photo(i, x, 1.19, 6.23, 4.70, (.48, .5))
        rrect(p.slide, x + .17, 5.23, 1.76, .51, "cream", line="white")
        centered(p, x + .21, 5.27, 1.68, .42, name, 22)
    card(p.slide, .37, 6.13, 12.59, .90, fill="white", line="cream_line")
    for i, (name, value) in enumerate(map(pair, p.fields["指标"])):
        x = .62 + i * 6.18
        p.label(x, 6.30, 1.28, .52, name, 22)
        p.label(x + 1.40, 6.22, 4.52, .71, value, 36, "number", color=("grass_d", "berry_d")[i])


def page05(p):
    p.photo(0, .63, 1.17, 12.07, 6.03, (.5, .06))
    labels = p.get("标签").split("｜")
    for i, (x, y) in enumerate(((.90, 4.06), (5.32, 6.44), (9.80, 1.59))):
        accent = ("sun", "sky", "grass")[i]
        w = text_width(labels[i], 22, True) + .80
        card(p.slide, x, y, w, .56, fill="cream", line="white", depth=.04)
        badge(p.slide, x + .27, y + .28, str(i + 1), fill=accent, d=.46, size=20, color="ink")
        p.words += 1
        p.label(x + .58, y + .05, w - .62, .46, labels[i], 22, "callout")


def page06(p):
    for i, (head, detail) in enumerate(map(pair, p.fields["卡片"])):
        x, y = .25 + i % 3 * 4.295, (1.105, 4.17)[i // 3]
        width = 4.24
        p.photo(i, x, y, width, 2.30)
        centered(p, x, y + 2.31, width, .40, head, 22)
        centered(p, x, y + 2.71, width, .34, detail, 18, "detail", color="ink2", bold=False)


def page07(p):
    p.photo(0, .37, 1.19, 7.65, 5.89, (.51, .5))
    x = 8.21
    head, quote = pair(p.get("标签"))
    book, chapter, page = quote.split(" · ")
    card(p.slide, x, 2.60, 4.75, 3.05, fill="sky_soft", line="white", depth=.08)
    p.visual_area += 4.75 * 3.05
    centered(p, x + .22, 2.77, 4.31, .52, head, 25)
    rrect(p.slide, x + .25, 3.40, 4.25, 1.99, "white", radius=.13)
    centered(p, x + .40, 3.49, 3.95, .93, book + "\n" + chapter, 22)
    centered(p, x + .40, 4.50, 3.95, .72, page, 36, "number", color="sky_d")
    for i, (value, name) in enumerate(map(pair, p.fields["指标"])):
        y = (1.21, 5.80)[i]
        centered(p, x, y, 4.75, .73, value, 38, "number", color=("berry_d", "grass_d")[i])
        centered(p, x, y + .74, 4.75, .35, name, 18, "detail", color="ink2", bold=False)


def page08(p):
    p.photo(0, .37, 1.73, 8.05, 4.86, (.93, .5))
    p.photo(1, 8.62, 1.73, 4.34, 4.43, (.40, .39))
    for x, name in zip((.43, 8.68), p.get("标签").split("｜"), strict=True):
        p.label(x, 1.20, 3.1, .48, name, 23)
    card(p.slide, .37, 6.69, 12.59, .48, fill="berry_soft", line="white", depth=.04)
    centered(p, .53, 6.72, 12.27, .41, p.get("推荐"), 20, "diagram")


def arch_icon(s, kind, cx, cy, color):
    """第 9 页的小图标：白色圆底 + 用基本形状拼的图形（不依赖图标字体）。"""
    circle(s, cx, cy, .80, "white")
    if kind == "browser":                      # 浏览器窗口：标题栏三个点
        rrect(s, cx - .27, cy - .21, .54, .42, color, radius=.06)
        rrect(s, cx - .22, cy - .08, .44, .25, "white", radius=.03)
        for i in range(3):
            circle(s, cx - .17 + i * .09, cy - .145, .05, "white")
    elif kind == "llm":                        # 大模型：两颗四角星
        shape(s, MSO_SHAPE.STAR_4_POINT, cx - .26, cy - .24, .38, .44, color)
        shape(s, MSO_SHAPE.STAR_4_POINT, cx + .04, cy - .02, .22, .26, color)
    elif kind == "pack":                       # 课程包：一摞书
        for i, (w, c) in enumerate(((.50, color), (.44, "sun_d"), (.48, "grass_d"))):
            rrect(s, cx - w / 2 + (i % 2) * .03, cy + .12 - i * .15, w, .13, c, radius=.04)
    elif kind == "gen":                        # 生成器：模板文档
        rrect(s, cx - .21, cy - .26, .42, .52, color, radius=.06)
        for y in (-.12, .01, .14):
            rrect(s, cx - .13, cy + y - .02, .26, .045, "white", radius=.02)
    elif kind == "search":                     # 教材检索：摊开的书
        rrect(s, cx - .29, cy - .19, .27, .38, color, radius=.05)
        rrect(s, cx + .02, cy - .19, .27, .38, color, radius=.05)
        for y in (-.08, .03, .14):
            rrect(s, cx - .23, cy + y - .02, .16, .035, "white", radius=.015)
            rrect(s, cx + .07, cy + y - .02, .16, .035, "white", radius=.015)
    elif kind == "code":                       # 代码判题：终端 + 对勾
        rrect(s, cx - .28, cy - .21, .56, .42, "ink", radius=.06)
        rrect(s, cx - .20, cy - .10, .14, .04, color, radius=.02)
        rrect(s, cx - .20, cy + .00, .22, .04, color, radius=.02)
        circle(s, cx + .14, cy + .08, .17, "grass_d")
    else:                                      # 语音：声波
        for i, hgt in enumerate((.16, .30, .46, .30, .16)):
            rrect(s, cx - .23 + i * .1, cy - hgt / 2, .06, hgt, color, radius=.03)


def page09(p):
    s = p.slide
    # 第一行：浏览器 ⇄ 编排器；右列：编排器 ⇅ 大模型，课程包 → 工具；左下：四个工具
    browser, orch, llm, pack = map(pair, p.fields["模块"])
    boxes = [
        (.45, 1.30, 4.50, 1.55, "sky", browser, "browser"),
        (5.68, 1.30, 7.20, 1.55, "sun", orch, None),
        (8.66, 3.58, 4.22, 1.50, "berry", llm, "llm"),
        (8.66, 5.38, 4.22, 1.50, "coral", pack, "pack"),
    ]
    for x, y, w, h, accent, (head, detail), icon in boxes:
        sticker(p, x, y, w, h, head, detail, accent)
        if icon:
            arch_icon(s, icon, x + .58, y + .50, f"{accent}_d")
    circle(s, 6.26, 1.80, .80, "white")         # 编排器里的小灯：它决定这一步给哪些工具
    mascot(s, 6.01, 1.49, .50, "cheer")

    # 小灯 = 编排器 + 大模型 + 工具（一句话说清"智能体"由什么组成）
    mascot(s, .52, 2.97, .48, "cheer")
    p.label(1.06, 3.00, 6.30, .44, p.get("组成"), 20, "callout", color="ink2")

    card(s, .45, 3.58, 7.00, 3.30, fill="grass_soft", line="white", depth=.07, radius=.20)
    rrect(s, 3.94, 3.86, .025, 2.74, fill="white", radius=.01)
    rrect(s, .78, 5.21, 6.34, .025, fill="white", radius=.01)
    icons = ("gen", "search", "code", "voice")
    for i, (head, detail) in enumerate(map(pair, p.fields["工具"])):
        x, y = .55 + i % 2 * 3.45, 3.80 + i // 2 * 1.60
        arch_icon(s, icons[i], x + .58, y + .62, "grass_d")
        p.label(x + 1.10, y + .06, 2.20, .60, head, 25, "diagram", align="left")
        p.label(x + 1.10, y + .70, 2.20, .44, detail, 18, "detail", color="ink2", bold=False, align="left")

    arrow(s, 5.06, 1.93, .51, .29, MSO_SHAPE.LEFT_RIGHT_ARROW, "sky_d")
    arrow(s, 10.62, 2.97, .30, .52, MSO_SHAPE.UP_DOWN_ARROW, "sun_d")
    p.label(11.00, 3.02, 1.85, .42, p.get("箭头1"), 18, "detail", color="sun_d", align="left")
    arrow(s, 7.62, 4.20, .92, .29, MSO_SHAPE.LEFT_RIGHT_ARROW, "berry_d")
    p.label(7.50, 3.70, 1.16, .40, p.get("箭头2"), 18, "detail", color="berry_d", align="center")
    arrow(s, 7.62, 5.99, .92, .29, MSO_SHAPE.LEFT_ARROW, "coral_d")
    p.label(7.50, 5.50, 1.16, .40, p.get("箭头3"), 18, "detail", color="coral_d", align="center")


def pipeline_icon(s, step, cx, cy, color):
    circle(s, cx, cy, 1.34, "white")
    if step == 0:
        rrect(s, cx - .34, cy - .40, .68, .80, color, radius=.09)
        rrect(s, cx - .16, cy - .47, .32, .14, "ink", radius=.06)
        for y in (-.18, .01, .20):
            rrect(s, cx - .21, cy + y, .42, .055, "white", radius=.025)
    elif step == 1:
        rrect(s, cx - .44, cy - .35, .88, .70, color, radius=.09)
        shape(s, MSO_SHAPE.ISOSCELES_TRIANGLE, cx - .34, cy - .03, .49, .28, "white")
        shape(s, MSO_SHAPE.ISOSCELES_TRIANGLE, cx - .02, cy + .04, .36, .21, "white")
        circle(s, cx + .21, cy - .18, .14, "white")
    elif step == 2:
        rrect(s, cx - .25, cy - .38, .61, .69, "grass", radius=.09)
        rrect(s, cx - .37, cy - .26, .62, .68, color, radius=.09)
        for y in (-.11, .05, .21):
            circle(s, cx - .22, cy + y + .025, .06, "white")
            rrect(s, cx - .13, cy + y, .25, .05, "white", radius=.02)
    elif step == 3:
        rrect(s, cx - .48, cy - .28, .96, .56, color, radius=.22)
        shape(s, MSO_SHAPE.CROSS, cx - .36, cy - .14, .27, .27, "white")
        circle(s, cx + .19, cy + .08, .12, "white")
        circle(s, cx + .32, cy - .07, .12, "white")
    else:
        heights = (.24, .43, .76, .52, .32)
        for i, height in enumerate(heights):
            rrect(s, cx - .41 + i * .18, cy - height / 2, .10, height, color, radius=.05)


def page10(p):
    s = p.slide
    for i, (head, detail) in enumerate(map(pair, p.fields["卡片"])):
        x = .40 + i * 2.52
        accent = ACCENTS[i]
        card(s, x, 1.48, 2.44, 3.30, fill=f"{accent}_soft", line="white", depth=.09)
        pipeline_icon(s, i, x + 1.22, 2.48, f"{accent}_d")
        centered(p, x + .11, 3.29, 2.22, .49, head, 25)
        centered(p, x + .10, 4.04, 2.24, .38, detail, 18, "detail", bold=False)
    for i in range(4):
        arrow(s, 2.76 + i * 2.52, 2.38, .23, .20, color="wood")
    card(s, .40, 5.27, 12.52, 1.60, fill="white", line="cream_line", depth=.08)
    for i, (value, name) in enumerate(map(pair, p.fields["指标"])):
        x = .47 + i * 2.072
        centered(p, x, 5.43, 2.05, .78, value, 42, "number", color="A25300" if i == 3 else ACCENTS[i % 5] + "_d")
        centered(p, x, 6.27, 2.05, .44, name, 22)


def page11(p):
    for i, (head, detail) in enumerate(map(pair, p.fields["卡片"])):
        x = .39 + i * 4.23
        accent = ACCENTS[i]
        card(p.slide, x, 1.40, 4.09, 5.53, fill=f"{accent}_soft", line="white", depth=.09)
        p.photo(i, x + .12, 1.54, 3.85, 2.95)
        centered(p, x + .12, 4.64, 3.85, 1.09, head, 25)
        centered(p, x + .12, 6.12, 3.85, .43, detail, 18, "detail", color="ink2", bold=False)


def ends(p, deck):
    s = p.slide
    deck.full_bg(s, ASSETS / "cover_bg.png")
    deck.logo(s, .25, .29, 2.42)
    if p.number == 1:
        p.label(1.19, 3.91, 7.13, .90, p.get("标题"), 44, color="blue")
        mascot(s, 6.45, 3.88, .85, "cheer")
        p.label(1.19, 4.86, 7.68, .59, p.get("主句"), 28, color="navy")
        p.label(1.19, 5.65, 5.34, .45, p.get("赛题"), 20, "detail", color="navy", bold=False)
    else:
        p.label(1.19, 3.92, 7.20, .77, p.get("主句"), 38, color="blue")
        link = p.label(1.19, 4.84, 6.98, .51, f"{p.get('体验')}  {p.get('地址')}", 24, color="navy")
        link.click_action.hyperlink.address = p.get("地址")
        qr = BytesIO()
        segno.make(p.get("地址"), micro=False, error="m").save(qr, kind="png", scale=18, border=4)
        picture(s, qr, 1.19, 5.59, w=1.54)
        mascot(s, 2.88, 6.27, .84, "cheer")


def build(pages, draft):
    deck = Deck()
    assert deck.prs.slide_width * 9 == deck.prs.slide_height * 16
    layouts = (page02, page03, page04, page05, page06, page07, page08, page09, page10, page11)
    accents = ("coral", "sun", "grass", "sun", "berry", "sky", "berry", "grass", "sun", "coral")
    rows = []
    elapsed = 0
    for number, (title, fields) in enumerate(pages, 1):
        p = Slide(deck, number, fields)
        if p.body:
            p.banner(accents[number - 2])
            layouts[number - 2](p)
            assert p.words <= (150 if number == 9 else 100), (number, p.words)
            if number in (3, 4, 5, 6, 7, 8):
                assert p.visual_area / AREA >= .55, (number, p.visual_area)
        else:
            ends(p, deck)
        value = p.get("讲稿")
        length = spoken_chars(value)
        start, elapsed = elapsed, elapsed + length
        duration = round(elapsed * .3) - round(start * .3)
        timing = f"{duration} 秒，累计 {clock(round(elapsed * .3))}"
        notes(p.slide, timing + "\n\n" + value)
        for para in p.slide.notes_slide.notes_text_frame.paragraphs:
            for run in para.runs:
                _set_font(run, SANS)
        rows.append((number, title, p.words, visible_chars(p.get("主句")), p.visual_area, length, timing, value))
    assert 1150 <= elapsed <= 1300, elapsed
    cp = deck.prs.core_properties
    cp.author = cp.last_modified_by = cp.subject = cp.keywords = cp.comments = cp.category = ""
    cp.title = "WickMind · 小灯"
    deck.save(draft)
    return rows


def render(draft, outdir):
    outdir.mkdir(parents=True, exist_ok=True)
    app = DispatchEx("PowerPoint.Application")
    pres = None
    owns_session = False
    try:
        # PowerPoint 是单实例应用。留有其他已打开文稿时仅关闭本次文稿。
        owns_session = app.Presentations.Count == 0
        pres = app.Presentations.Open(str(draft), False, False, False)
        pres.SaveAs(str(OUT), 24)
        for i in range(1, pres.Slides.Count + 1):
            pres.Slides(i).Export(str(outdir / f"page-{i:02d}.png"), "PNG", 1920, 1080)
    finally:
        if pres is not None:
            pres.Close()
        if owns_session:
            app.Quit()
    width, height = 640, 360
    sheet = Image.new("RGB", (width * 3 + 32, height * 4 + 40), "#E3D7BB")
    for i in range(MAX_PAGES):
        with Image.open(outdir / f"page-{i + 1:02d}.png") as page:
            sheet.paste(page.resize((width, height), Image.Resampling.LANCZOS),
                        (8 + i % 3 * (width + 8), 8 + i // 3 * (height + 8)))
    sheet.save(outdir / "montage.png")


def anonymize_and_check(rows):
    from pptx import Presentation
    from pptx.oxml.ns import qn

    buffer = BytesIO()
    with zipfile.ZipFile(OUT) as src, zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as dst:
        for item in src.infolist():
            data = src.read(item)
            if item.filename == "docProps/core.xml":
                core = etree.fromstring(data)
                for key in ("dc:creator", "cp:lastModifiedBy"):
                    child = core.find(qn(key))
                    if child is not None:
                        child.text = None
                data = etree.tostring(core, encoding="UTF-8", xml_declaration=True, standalone=True)
            dst.writestr(item, data)
    OUT.write_bytes(buffer.getvalue())

    bad = []
    with zipfile.ZipFile(OUT) as z:
        for name in z.namelist():
            if name.endswith(".xml"):
                xml = re.sub(r"<[^>]+>", " ", z.read(name).decode("utf-8"))
                bad.extend((name, hit.group(0)) for hit in BAD.finditer(xml))
                if name.startswith("ppt/slides/"):
                    assert not re.search(r"\{\{[^}]+\}\}", xml), name
    assert not bad, bad
    ppt = Presentation(OUT)
    assert len(ppt.slides) == MAX_PAGES and ppt.slide_width * 9 == ppt.slide_height * 16
    assert not ppt.core_properties.author and not ppt.core_properties.last_modified_by
    for slide, row in zip(ppt.slides, rows, strict=True):
        number, _, expected, _, _, _, timing, note = row
        assert slide.notes_slide.notes_text_frame.text == timing + "\n\n" + note
        if 2 <= number <= 11:
            shapes = [sh for sh in slide.shapes if sh.has_text_frame and sh.text and sh.name != "页脚"]
            assert sum(visible_chars(sh.text) for sh in shapes) == expected, (number, expected)
            for sh in shapes:
                for para in sh.text_frame.paragraphs:
                    for run in para.runs:
                        assert run.font.name == SANS and run.font.size.pt >= 18, (number, run.text)
    assert OUT.stat().st_size < 100_000_000


def write_docs(rows):
    total = sum(row[5] for row in rows)
    doc = ["# WickMind 决赛答辩讲稿 v5", "",
           f"共 {total} 字，按每分钟 200 字约 {total / 200:.1f} 分钟，预计 {clock(round(total * .3))}。", ""]
    stats = ["| 页 | 内容 | 可见字数 | 主句字数 | 主视觉面积 |", "| --- | --- | ---: | ---: | ---: |"]
    for n, title, words, headline, visual, length, timing, note in rows:
        doc.extend((f"## {n:02d} {title}（{length} 字，{timing}）", "", note, ""))
        if 2 <= n <= 11:
            area = f"{visual / AREA:.1%}" if n in (3, 4, 5, 6, 7, 8) else "免检"
            stats.append(f"| {n:02d} | {title} | {words} | {headline} | {area} |")
    (V5 / "讲稿.md").write_text("\n".join(doc), encoding="utf-8")
    content = (V5 / "README.md").read_text(encoding="utf-8")
    marker = "<!-- 构建统计 -->"
    (V5 / "README.md").write_text(content.split(marker)[0] + marker + "\n\n" + "\n".join(stats) + "\n", encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--render-dir", type=Path, default=RENDER, help="逐页 PNG 输出目录")
    args = parser.parse_args()
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    work = ROOT / "_待删除" / "PPT-v5-核对" / stamp
    work.mkdir(parents=True)
    draft = work / OUT.name
    rows = build(parse_spec(), draft)
    render(draft, args.render_dir.resolve())
    anonymize_and_check(rows)
    write_docs(rows)
    print(f"[v5] {len(rows)} 页，匿名命中 0，讲稿 {sum(r[5] for r in rows)} 字，{OUT.stat().st_size / 1e6:.2f} MB")
    print("[v5] 正文", [(r[0], r[2]) for r in rows[1:-1]])
    print("[v5] 渲染", args.render_dir.resolve())


if __name__ == "__main__":
    main()
