# -*- coding: utf-8 -*-
"""WickMind 决赛海报（作品展示用）生成脚本。

做法：
  1. 先定网格骨架（马赛克：面板共用边、每条边只画一次、直角），坐标全部由下面的常量算出；
  2. reportlab 画内容层（矢量 PDF，页面尺寸同模板，背景透明，中文字体子集内嵌，截图按成品分辨率内嵌）；
  3. pypdf 把内容层叠到主办方模板第 2 页上 -> WickMind-海报-v3.pdf；pdftoppm 出预览 PNG；
  4. 每次都跑碰撞检查，最后一行打印 `layout issues: none` 才算过。

坐标约定：单位 pt，原点在页面左上角、y 向下（画的时候再翻成 PDF 坐标）。
成品比例 1:10（模板浅灰区宽 425.28 pt = 1.5 m），所以 1 pt ≈ 3.53 mm 成品尺寸。

运行：
  $env:PYTHONIOENCODING='utf-8'
  D:/Programs/DevEnvironments/Anaconda/anaconda3/envs/myenv/python.exe 提交材料/海报/make_poster_v3.py
第一次运行会把 Noto Sans SC 可变字体实例化成常规 / 粗体两个静态 TTF，缓存在 _build/（约 30 s）。
"""
from __future__ import annotations

import io
import math
import subprocess
import sys
import os
from pathlib import Path

from PIL import Image
from pypdf import PdfReader, PdfWriter
from reportlab.lib.colors import HexColor
from reportlab.lib.utils import ImageReader
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
TEMPLATE = ROOT / "通知" / "决赛" / "附件3：决赛海报模版" / "附件3：决赛海报模板.ai"
BUILD = HERE / "_build"
OUT_PDF = HERE / "WickMind-海报-v3.pdf"
OUT_PNG = HERE / "WickMind-海报-v3-预览.png"
POPPLER = Path(sys.executable).parent / "Library" / "bin"
font_dir = Path(os.environ["WINDIR"]) / "Fonts" if os.name == "nt" else Path.home() / "Library/Fonts"
VF_FONT = font_dir / "NotoSansSC-VF.ttf"

# ---------------------------------------------------------------- 模板实测（pdftoppm 300 dpi 渲染后逐像素量）
PAGE_W, PAGE_H = 453.543, 680.315
GRAY = (14.16, 89.52, 439.44, 650.64)      # 第 2 页浅灰底板（=1.5 m 宽的设计区 + 作品名行）
NAME_IN = (74.20, 98.20, 345.40, 120.00)   # 作品名黑框的内沿（边框 0.8 pt）
RULE = (127.68, 130.56)                    # 第 1 页作品名行下的深蓝横线（设计区上沿）
CORE_LINE = 514.6                          # 第 1 页 1.36 m / 0.48 m 分界虚线中线

# ---------------------------------------------------------------- 游戏版配色（frontend/src/app/game.css）
INK = HexColor("#2B2340")
INK2 = HexColor("#6B6480")
BG = HexColor("#FFF8EA")
LINE = HexColor("#E3D7BB")
SKY = HexColor("#4FB3FF")
GRASS = HexColor("#5CC46B")
SUN = HexColor("#FFC93C")
CORAL = HexColor("#FF7A6B")
BERRY = HexColor("#B36BFF")
WHITE = HexColor("#FFFFFF")
FLAME, INNER, FACE = HexColor("#F5AE39"), HexColor("#FFE196"), HexColor("#392A1E")

# ---------------------------------------------------------------- 字号（pt；成品 = ×3.53 mm）
FS_NAME = 13.0      # 作品名（≈4.6 cm）
FS_SLOGAN = 13.5    # 标语
FS_HEAD = 11.0      # 区块标题（≥11 pt ≈ 3.9 cm）
FS_NUM = 14.0       # 硬数字
FS_CELL = 8.1       # 格子标题
FS_BODY = 5.5       # 说明正文
FS_SMALL = 5.0      # 技术栈与网址
MIN_BODY, MIN_TITLE = 5.0, 11.0

# ---------------------------------------------------------------- 骨架网格
FX0, FX1 = GRAY[0] + 6.0, GRAY[2] - 6.0            # 设计区左右边（左右各留 6 pt 浅灰边）
FW = FX1 - FX0                                      # 413.28
COL4 = [FX0 + FW * i / 4 for i in range(5)]         # 4 等分列：六宫格 3 列 + 个性化路径 1 列
COL5 = [FX0 + FW * i / 5 for i in range(6)]         # 5 等分列：学段区
XD = COL4[3]                                        # 个性化路径列 / 在线体验列的左边

HEAD_H = 17.0       # 区块标题条
CAP_H = 21.0        # 六宫格说明条
LAB_H = 26.0        # 学段列说明条
PAD = 3.5           # 截图与格子的间距

Y0 = RULE[1] + 3.5                                  # 核心区上沿
YA1 = Y0 + 46.0                                     # 定位条
YB1 = YA1 + 102.0                                   # 学段自适应
YC1 = CORE_LINE - 1.6                               # 六种学习方式 + 个性化路径（到 1.36 m 线为止）
YN0 = CORE_LINE + 1.6                               # 非核心区（0.48 m，可能被桌椅挡住）
YN1 = GRAY[3] - 4.0
STACK_H = 14.0

X_MASCOT = FX0 + 44.0                               # 定位条：吉祥物 | 标语 | 数字

# ---------------------------------------------------------------- 截图，裁切坐标按原图像素
GAME = Path("docs/决赛/截图-游戏版")
PPT = Path("提交材料/PPT/v4/shots")
SHOT = {
    "selector": (GAME / "动画与面板/07-面板-kid-换学段教材-1366.png", (208, 84, 1165, 684)),
    "p1": (PPT / "extra/小学低年级-场景课-第4课.png", (36, 12, 3164, 1770)),
    "p2": (PPT / "02-闯关地图-小学.png", (90, 10, 3150, 1780)),
    "p3": (GAME / "验收/junior/10-u2-1-scene-1366.png", (42, 3, 1324, 765)),
    "p4": (PPT / "04-场景课-高中.png", (48, 8, 3152, 1772)),
    "qa": (PPT / "13-实时通话.png", (1161, 725, 2039, 1409)),
    "anim": (PPT / "08-看动画.png", (499, 73, 2722, 1717)),
    "story": (PPT / "09-听故事.png", (503, 96, 2705, 1721)),
    "quiz": (PPT / "20-游戏-排序交换.png", (484, 73, 2727, 1717)),
    "code": (GAME / "写代码/高中-决策树-3-提交通过.png", (171, 264, 704, 712)),
    "material": (GAME / "学习资料/03-小学高年级-教学视频.png", (246, 42, 1354, 857)),
    "graph": (PPT / "06-知识星图.png", (811, 22, 3195, 1785)),
    "progress": (PPT / "14-成就墙.png", (165, 273, 1335, 1256)),
}
MIN_DPI = 150
PT_PER_INCH = (GRAY[2] - GRAY[0]) / (1500 / 25.4)

# ---------------------------------------------------------------- 文案（数据见 PPT/v4/待填数字.md，回答上限见 pack.yaml）
TITLE = "WickMind 小灯——AI 通识课闯关学习助教"
SLOGAN = ["从小学到高中，每节课都是一关游戏；", "不会就问小灯，回答带教材出处。"]
SLOGAN_MARK = [("一关游戏", 0), ("教材出处", 1)]
NUMBERS = [("4", "个学段"), ("25", "本教材目录"), ("138", "节场景课"), ("6", "种学习方式")]
FLOW = "学段 → 教材版本 → 册 → 单元 → 课"
STAGES = [
    ("selector", "选学段与教材", ("按自己的教材选课", "换教材保留掌握度")),
    ("p1", "小学低年级", ("童趣画风 · 听故事", "回答上限 200 字")),
    ("p2", "小学高年级", ("地图闯关 · 看动画", "回答上限 400 字")),
    ("p3", "初中", ("沉浸场景 · 探原理", "回答上限 700 字")),
    ("p4", "高中", ("沉稳画风 · 写代码", "回答上限 1200 字")),
]
MODES = [
    ("qa", "问小灯", "实时通话 · 回答带教材出处", SKY),
    ("anim", "讲解动画", "边看边听 · 可暂停单步", SUN),
    ("story", "绘本", "42 本绘本 · 插图与朗读", BERRY),
    ("quiz", "玩一玩 / 考考你", "小游戏闯关 · 答题攒连击", GRASS),
    ("code", "写代码", "99 道 Python 题 · 判题", CORAL),
    ("material", "学习资料与教学视频", "讲义、习题、课件与 8 条视频", SUN),
]
PATH_CELLS = [
    ("graph", "知识星图", "更新掌握度，推荐下一关并写理由", BERRY),
    ("progress", "成就墙 / 贴纸册", "完成关卡 · 记录星星与贴纸", GRASS),
]
ARCH_SERVICES = [
    "教材检索 · 回答附教材出处",
    "课程包  学段/教材/场景/题库/小游戏/配音",
    "服务端代码判题",
    "实时语音 · OpenAI Realtime",
    "大模型 · 生图 · 语音合成",
]
ARCH_NOTE = "预先生成 + 机器审核，现场点开即得；加学段、加教材只改课程包。"
STACK = "Next.js 15 · TypeScript · Tailwind v4  /  FastAPI · MySQL 8  /  NumPy · Python  /  OpenAI Realtime"
URL = "https://47.97.245.232/"

# ================================================================ 字体
def ensure_fonts() -> tuple[str, str]:
    """把 Noto Sans SC 可变字体实例化成 Regular(400) / Bold(700) 静态 TTF（reportlab 不认可变字体）。"""
    BUILD.mkdir(exist_ok=True)
    out = {}
    for w, style in ((400, "Regular"), (700, "Bold")):
        p = BUILD / f"NotoSansSC-{style}.ttf"
        if not p.exists():
            if not VF_FONT.is_file():
                raise FileNotFoundError(f"海报需要原字体：{VF_FONT}")
            from fontTools.ttLib import TTFont as FTFont
            from fontTools.varLib import instancer
            f = instancer.instantiateVariableFont(FTFont(str(VF_FONT)), {"wght": w}, updateFontNames=False)
            name = f["name"]
            for nid, val in ((1, "Noto Sans SC"), (2, style), (4, f"Noto Sans SC {style}"),
                             (6, f"NotoSansSC-{style}"), (16, "Noto Sans SC"), (17, style)):
                name.removeNames(nameID=nid)
                name.setName(val, nid, 3, 1, 0x409)
            f.save(str(p))
        key = f"Noto-{style}"
        pdfmetrics.registerFont(TTFont(key, str(p)))
        out[style] = key
    return out["Regular"], out["Bold"]


F_REG, F_BOLD = None, None
ASC = 0.88   # Noto Sans SC ascent / em（descent 0.12）


def tw(s: str, size: float, bold: bool = False) -> float:
    return pdfmetrics.stringWidth(s, F_BOLD if bold else F_REG, size)




# ================================================================ 画布与记录（碰撞检查用）
ITEMS: list[dict] = []
SEGS: list[dict] = []   # 连线（检查是否压字）
ISSUES: list[str] = []


def Y(y: float) -> float:
    return PAGE_H - y


class Poster:
    def __init__(self, c: canvas.Canvas):
        self.c = c

    # ---- 基本图形
    def rect(self, x0, y0, x1, y1, fill=None, stroke=None, lw=0.5, alpha=None):
        c = self.c
        c.saveState()
        if fill is not None:
            c.setFillColor(fill)
            if alpha is not None:
                c.setFillAlpha(alpha)
        if stroke is not None:
            c.setStrokeColor(stroke)
            c.setLineWidth(lw)
            c.setLineJoin(0)
        c.rect(x0, Y(y1), x1 - x0, y1 - y0, stroke=1 if stroke is not None else 0,
               fill=1 if fill is not None else 0)
        c.restoreState()

    def line(self, x0, y0, x1, y1, color=LINE, lw=0.5, record=None):
        c = self.c
        c.saveState()
        c.setStrokeColor(color)
        c.setLineWidth(lw)
        c.setLineCap(2)
        c.line(x0, Y(y0), x1, Y(y1))
        c.restoreState()
        if record:
            SEGS.append({"p": (x0, y0), "q": (x1, y1), "name": record})

    def arrow_head(self, x, y, direction, color=INK2, size=2.2):
        """实心三角箭头，尖端在 (x, y)，direction ∈ r / l。"""
        c = self.c
        d = 1 if direction == "r" else -1
        p = c.beginPath()
        p.moveTo(x, Y(y))
        p.lineTo(x - d * size * 1.4, Y(y - size * 0.75))
        p.lineTo(x - d * size * 1.4, Y(y + size * 0.75))
        p.close()
        c.saveState()
        c.setFillColor(color)
        c.drawPath(p, stroke=0, fill=1)
        c.restoreState()

    # ---- 文字
    def text(self, x, top, s, size, *, bold=False, color=INK, cell=None, anchor="l", role="body",
             name=None, core=True):
        w = tw(s, size, bold)
        if anchor == "c":
            x -= w / 2
        elif anchor == "r":
            x -= w
        c = self.c
        c.setFont(F_BOLD if bold else F_REG, size)
        c.setFillColor(color)
        c.drawString(x, Y(top + ASC * size), s)
        ITEMS.append({"kind": "text", "rect": (x, top, x + w, top + size), "cell": cell, "s": s,
                      "size": size, "role": role, "core": core, "name": name or s[:14]})
        return w

    def lines(self, x, top, rows, size, lead, **kw):
        for i, s in enumerate(rows):
            self.text(x, top + i * lead, s, size, **kw)
        return len(rows) * lead

    # ---- 图片
    def image(self, key, area, cell):
        path, focus = SHOT[key]
        with Image.open(ROOT / path) as im:
            if not _inside(focus, (0, 0, im.width, im.height)):
                ISSUES.append(f"crop {key}: focus outside source")
            crop = im.crop(focus).convert("RGB")
        ax0, ay0, ax1, ay1 = area
        aw, ah = ax1 - ax0, ay1 - ay0
        scale = min(aw / crop.width, ah / crop.height)
        dw, dh = crop.width * scale, crop.height * scale
        x, y = ax0 + (aw - dw) / 2, ay0 + (ah - dh) / 2
        native_dpi = PT_PER_INCH / scale
        px = f"{crop.width}x{crop.height}"
        if native_dpi < MIN_DPI:
            factor = MIN_DPI / native_dpi
            crop = crop.resize((math.ceil(crop.width * factor), math.ceil(crop.height * factor)),
                               Image.Resampling.LANCZOS)

        # 用高质量 JPEG 嵌入照片与界面，限制文件体积。
        encoded = io.BytesIO()
        crop.save(encoded, format="JPEG", quality=96, subsampling=0)
        encoded.seek(0)
        self.c.drawImage(ImageReader(encoded), x, Y(y + dh), width=dw, height=dh)
        self.rect(x, y, x + dw, y + dh, stroke=LINE, lw=0.4)
        ITEMS.append({"kind": "image", "rect": (x, y, x + dw, y + dh), "cell": cell,
                      "name": key, "core": True, "px": px, "src": path.as_posix(),
                      "native_dpi": native_dpi,
                      "dpi": min(crop.width / dw, crop.height / dh) * PT_PER_INCH})

    def cell(self, x0, y0, x1, y1, fill=None):
        if fill is not None:
            self.rect(x0, y0, x1, y1, fill=fill)
        return (x0, y0, x1, y1)

    # ---- 吉祥物（照 mascot.tsx idle 态画，64×64 视框）
    def mascot(self, cx, cy, size):
        c = self.c
        s = size / 64.0
        c.saveState()
        c.translate(cx - 32 * s, Y(cy - 32 * s))
        c.scale(s, -s)   # 之后用 SVG 坐标（y 向下）
        k = 0.5523

        def flame(pts_top, r, cyc, color):
            # 顶点 -> 右侧曲线 -> 下半圆 -> 左侧曲线
            (x0, y0), (c1, c2, p1) = pts_top
            p = c.beginPath()
            p.moveTo(x0, y0)
            p.curveTo(*c1, *c2, *p1)
            xr = p1[0]
            p.curveTo(xr, cyc + k * r, 32 + k * r, cyc + r, 32, cyc + r)
            p.curveTo(32 - k * r, cyc + r, 64 - xr, cyc + k * r, 64 - xr, cyc)
            p.curveTo(64 - c2[0], c2[1], 64 - c1[0], c1[1], x0, y0)
            p.close()
            c.setFillColor(color)
            c.drawPath(p, stroke=0, fill=1)

        flame(((32, 6), ((43, 19), (50, 27), (50, 38))), 18, 38, FLAME)
        flame(((32, 18), ((38, 26), (42, 31), (42, 38))), 10, 38, INNER)
        c.setFillColor(FACE)
        c.circle(25.5, 37, 2.5, stroke=0, fill=1)
        c.circle(38.5, 37, 2.5, stroke=0, fill=1)
        c.setStrokeColor(FACE)
        c.setLineWidth(2.4)
        c.setLineCap(1)
        p = c.beginPath()
        p.moveTo(26, 43)
        p.curveTo(30, 46.33, 34, 46.33, 38, 43)
        c.drawPath(p, stroke=1, fill=0)
        c.setFillColor(INK)
        c.roundRect(25, 53, 14, 5, 2.5, stroke=0, fill=1)
        c.setFillColor(INK2)
        c.roundRect(20, 57, 24, 4, 2, stroke=0, fill=1)
        c.restoreState()
        ITEMS.append({"kind": "icon", "rect": (cx - size * 0.3, cy - size * 0.42, cx + size * 0.3, cy + size * 0.46),
                      "cell": None, "name": "mascot", "core": True})

    # ---- 二维码（矢量）
    def qr(self, x0, y0, size, data):
        import segno
        q = segno.make(data, error="m", micro=False)
        m = [list(r) for r in q.matrix]
        n = len(m)
        mod = size / n
        c = self.c
        c.saveState()
        c.setFillColor(INK)
        for r, row in enumerate(m):
            col = 0
            while col < n:
                if row[col]:
                    start = col
                    while col < n and row[col]:
                        col += 1
                    c.rect(x0 + start * mod, Y(y0 + (r + 1) * mod), (col - start) * mod, mod * 1.0004,
                           stroke=0, fill=1)
                else:
                    col += 1
        c.restoreState()
        ITEMS.append({"kind": "image", "rect": (x0, y0, x0 + size, y0 + size), "cell": None,
                      "name": "qr", "core": False, "px": f"{n}x{n} modules", "src": data, "dpi": 0})
        return n


# ================================================================ 各区块
def header_band(P: Poster, x0, x1, y0, num, title, accent, core=True):
    cell = (x0, y0, x1, y0 + HEAD_H)
    P.rect(*cell, fill=INK)
    top = y0 + (HEAD_H - FS_HEAD) / 2
    w = P.text(x0 + 6, top, num, FS_HEAD, bold=True, color=accent, cell=cell, role="title", core=core)
    P.text(x0 + 11 + w, top, title, FS_HEAD, bold=True, color=WHITE, cell=cell, role="title", core=core)
    return cell


def layout_name(P: Poster):
    x0, y0, x1, y1 = NAME_IN
    size = FS_NAME
    while tw(TITLE, size, True) > (x1 - x0) - 10:
        size -= 0.25
    P.text(x0 + 5, y0 + (y1 - y0 - size) / 2, TITLE, size, bold=True, color=INK, cell=NAME_IN,
           role="title", name="作品名")
    return size


def layout_hero(P: Poster):
    P.mascot((FX0 + X_MASCOT) / 2, (Y0 + YA1) / 2 + 1, 39)
    lead = FS_SLOGAN * 1.25
    x_text = X_MASCOT + 2
    x_num = x_text + max(tw(s, FS_SLOGAN, True) for s in SLOGAN) + 10
    cell = (X_MASCOT, Y0, x_num, YA1)
    top0 = Y0 + (YA1 - Y0 - lead - FS_SLOGAN) / 2
    for word, row in SLOGAN_MARK:
        start = SLOGAN[row].index(word)
        left = x_text + tw(SLOGAN[row][:start], FS_SLOGAN, True)
        top = top0 + row * lead
        P.rect(left, top + FS_SLOGAN * 0.58, left + tw(word, FS_SLOGAN, True),
               top + FS_SLOGAN, fill=SUN, alpha=0.67)
    P.lines(x_text, top0, SLOGAN, FS_SLOGAN, lead, bold=True, cell=cell, role="title")

    for i, ((num, label), color) in enumerate(zip(NUMBERS, (SKY, GRASS, CORAL, BERRY))):
        row, col = divmod(i, 2)
        w, h = (FX1 - x_num) / 2, (YA1 - Y0) / 2
        x0, y0 = x_num + col * w, Y0 + row * h
        cell = P.cell(x0, y0, x0 + w, y0 + h, fill=WHITE)
        P.rect(x0 + 3, y0 + 4, x0 + 4.5, y0 + h - 4, fill=color)
        P.text(x0 + 7, y0 + 1, num, FS_NUM, bold=True, cell=cell)
        P.text(x0 + 7, y0 + 15.4, label, FS_BODY, color=INK, cell=cell)
    P.line(x_num, Y0, x_num, YA1)
    P.line((x_num + FX1) / 2, Y0, (x_num + FX1) / 2, YA1)
    P.line(x_num, (Y0 + YA1) / 2, FX1, (Y0 + YA1) / 2)


def layout_stages(P: Poster):
    band = header_band(P, FX0, FX1, YA1, "01", "学段自适应", SKY)
    P.text(FX1 - 6, YA1 + (HEAD_H - 7) / 2, FLOW, 7, bold=True, color=WHITE, cell=band, anchor="r")
    y0 = YA1 + HEAD_H
    for i, ((key, title, rows), color) in enumerate(zip(STAGES, (SKY, SUN, GRASS, BERRY, CORAL))):
        x0, x1 = COL5[i:i + 2]
        cell = P.cell(x0, y0, x1, YB1, fill=WHITE)
        P.rect(x0 + PAD, y0 + 5, x0 + PAD + 2, y0 + 11.8, fill=color)
        P.text(x0 + PAD + 5, y0 + 4, title, FS_CELL, bold=True, cell=cell)
        P.lines(x0 + PAD + 5, y0 + 13.5, rows, FS_BODY, 6.5, color=INK, cell=cell)
        P.image(key, (x0 + PAD, y0 + LAB_H + 2, x1 - PAD, YB1 - PAD), cell)
        if i:
            P.line(x0, y0, x0, YB1)


def layout_modes_and_path(P: Poster):
    y0 = YB1
    header_band(P, FX0, XD, y0, "02", "六种学习方式", GRASS)
    header_band(P, XD, FX1, y0, "03", "个性化路径", BERRY)
    chip = "实时语音 · 读给我听"
    fs = 6.4
    right = XD - 5
    left = right - tw(chip, fs, True) - 9
    badge = P.cell(left, y0 + 3.5, right, y0 + HEAD_H - 3.5, fill=SUN)
    P.text(left + 4.5, y0 + (HEAD_H - fs) / 2, chip, fs, bold=True, cell=badge)

    top = y0 + HEAD_H
    row_h = (YC1 - top) / 2
    for i, (key, title, desc, color) in enumerate((*MODES[:3], PATH_CELLS[0], *MODES[3:], PATH_CELLS[1])):
        row, col = divmod(i, 4)
        x0, x1 = COL4[col:col + 2]
        y0, y1 = top + row * row_h, top + (row + 1) * row_h
        cell = P.cell(x0, y0, x1, y1, fill=WHITE if col < 3 else BG)
        P.rect(x0 + 5, y0 + 5, x0 + 7, y0 + 13, fill=color)
        P.text(x0 + 10, y0 + 4.5, title, FS_CELL, bold=True, cell=cell)
        P.text(x0 + 10, y0 + 14, desc, FS_BODY, color=INK, cell=cell)
        P.image(key, (x0 + PAD, y0 + CAP_H + 1.5, x1 - PAD, y1 - PAD), cell)
    for x in COL4[1:4]:
        P.line(x, top, x, YC1, color=INK if x == XD else LINE, lw=0.8 if x == XD else 0.5)
    P.line(FX0, top + row_h, FX1, top + row_h)


def layout_noncore(P: Poster):
    header_band(P, FX0, XD, YN0, "04", "技术架构", SKY, core=False)
    header_band(P, XD, FX1, YN0, "05", "在线体验", SUN, core=False)
    ya0, ya1 = YN0 + HEAD_H, YN1 - STACK_H
    arch_cell = P.cell(FX0, ya0, XD, ya1, fill=BG)
    note_y = ya1 - 15
    service_x = XD - 132
    centers = []
    for i, (label, accent) in enumerate(zip(ARCH_SERVICES, (SKY, GRASS, CORAL, BERRY, SUN))):
        top = ya0 + 4 + i * 14.8
        box = (service_x, top, XD - 6, top + 12)
        P.rect(*box, fill=WHITE, stroke=LINE)
        P.rect(service_x, top, service_x + 2, top + 12, fill=accent)
        ITEMS.append({"kind": "box", "rect": box, "cell": arch_cell, "name": label, "core": False})
        P.text(service_x + 5, top + 3.25, label, FS_BODY, bold=True, cell=box, core=False)
        centers.append(top + 6)

    bus_x = service_x - 9
    ym = centers[2]
    browser = (FX0 + 6, ym - 18, FX0 + 69, ym + 18)
    api = (FX0 + 80, ym - 18, bus_x - 10, ym + 18)
    for box, label, lines, accent in (
        (browser, "浏览器", ("Next.js 游戏界面", "闯关地图 · 场景课"), SKY),
        (api, "FastAPI 编排器", ("按课堂步骤给工具", "固定模板生成活动"), GRASS),
    ):
        x0, y0, x1, _ = box
        P.rect(*box, fill=WHITE, stroke=LINE)
        P.rect(x0, y0, x1, y0 + 2, fill=accent)
        ITEMS.append({"kind": "box", "rect": box, "cell": arch_cell, "name": label, "core": False})
        mid = (x0 + x1) / 2
        P.text(mid, y0 + 6, label, 7.1, bold=True, cell=box, anchor="c", core=False)
        P.lines(mid, y0 + 16, lines, FS_BODY, 8, cell=box, anchor="c", core=False)

    P.line(browser[2], ym, api[0], ym, color=INK2, lw=0.7, record="web-api")
    P.arrow_head(api[0], ym, "r")
    P.arrow_head(browser[2], ym, "l")
    P.line(api[2], ym, bus_x, ym, color=INK2, lw=0.7, record="api-bus")
    P.line(bus_x, centers[0], bus_x, centers[-1], color=INK2, lw=0.7, record="bus")
    for cy in centers:
        P.line(bus_x, cy, service_x, cy, color=INK2, lw=0.7, record="bus-svc")
        P.arrow_head(service_x, cy, "r")

    note = P.cell(FX0 + 6, note_y, XD - 6, ya1 - 2, fill=WHITE)
    P.rect(note[0], note[1], note[0] + 2, note[3], fill=SUN)
    P.text(note[0] + 5, note_y + 3, ARCH_NOTE, 6.2, bold=True, cell=note, core=False)
    stack = P.cell(FX0, ya1, XD, YN1, fill=WHITE)
    P.text(FX0 + 6, ya1 + (STACK_H - FS_SMALL) / 2, STACK, FS_SMALL, color=INK2, cell=stack, core=False)

    qc = P.cell(XD, ya0, FX1, YN1, fill=WHITE)
    qs = 72.0
    mid = (XD + FX1) / 2
    x = mid - qs / 2
    y = ya0 + 12.5
    n = P.qr(x, y, qs, URL)
    url_top = y + qs + 13
    quiet = min(x - XD, FX1 - x - qs, y - ya0, url_top - y - qs) / (qs / n)
    if quiet < 4:
        ISSUES.append(f"QR quiet zone {quiet:.2f} modules < 4")
    P.text(mid, url_top, URL, FS_SMALL, color=INK, cell=qc, anchor="c", core=False)
    P.line(XD, ya0, XD, YN1, color=INK, lw=0.8)
    P.line(FX0, ya1, XD, ya1)

def frames(P: Poster):
    for (x0, y0, x1, y1) in ((FX0, Y0, FX1, YC1), (FX0, YN0, FX1, YN1)):
        P.rect(x0, y0, x1, y1, stroke=INK, lw=0.9)


# ================================================================ 碰撞检查
def _inter(a, b, pad=0.0):
    return (min(a[2], b[2]) - max(a[0], b[0]) > pad) and (min(a[3], b[3]) - max(a[1], b[1]) > pad)


def _inside(a, b, eps=0.01):
    return a[0] >= b[0] - eps and a[1] >= b[1] - eps and a[2] <= b[2] + eps and a[3] <= b[3] + eps


def _seg_hits(r, p, q):
    (x0, y0), (x1, y1) = p, q
    if y0 == y1:   # 水平
        return r[1] < y0 < r[3] and min(x0, x1) < r[2] and max(x0, x1) > r[0]
    return r[0] < x0 < r[2] and min(y0, y1) < r[3] and max(y0, y1) > r[1]


def checks(name_size):
    iss = list(ISSUES)
    texts = [t for t in ITEMS if t["kind"] == "text"]
    solids = [t for t in ITEMS if t["kind"] in ("image", "icon")]
    boxes = [t for t in ITEMS if t["kind"] == "box"]
    gray = GRAY
    for it in ITEMS:
        r = it["rect"]
        if not _inside(r, gray):
            iss.append(f"outside gray area: {it['name']} {tuple(round(v, 1) for v in r)}")
        if it["name"] == "作品名":
            if not _inside(r, NAME_IN):
                iss.append("作品名越出模板框")
            continue
        if it.get("core") and r[3] > CORE_LINE - 0.5:
            iss.append(f"core item below 1.36 m line: {it['name']} y1={r[3]:.1f}")
        if it.get("core") is False and r[1] < CORE_LINE:
            iss.append(f"non-core item above 1.36 m line: {it['name']}")
        if it.get("core") and r[1] < RULE[1]:
            iss.append(f"item above design area: {it['name']}")
        if it.get("cell") and not _inside(r, it["cell"]):
            iss.append(f"{it['kind']} leaves cell: {it['name']!r}")
    for t in texts:
        if t["size"] < MIN_BODY:
            iss.append(f"font too small {t['size']}: {t['s']!r}")
        if t["role"] == "title" and t["size"] < MIN_TITLE:
            iss.append(f"title font too small {t['size']}: {t['s']!r}")
    for i in range(len(texts)):
        for j in range(i + 1, len(texts)):
            if _inter(texts[i]["rect"], texts[j]["rect"], 0.05):
                iss.append(f"text/text: {texts[i]['s']!r} x {texts[j]['s']!r}")
    for t in texts:
        for s in solids:
            if _inter(t["rect"], s["rect"], 0.05):
                iss.append(f"text/image: {t['s']!r} x {s['name']}")
        for s in SEGS:
            if _seg_hits(t["rect"], s["p"], s["q"]):
                iss.append(f"text/line: {t['s']!r} x {s['name']}")
    for i in range(len(solids)):
        for j in range(i + 1, len(solids)):
            if _inter(solids[i]["rect"], solids[j]["rect"], 0.05):
                iss.append(f"image/image: {solids[i]['name']} x {solids[j]['name']}")
    for i in range(len(boxes)):
        for j in range(i + 1, len(boxes)):
            if _inter(boxes[i]["rect"], boxes[j]["rect"], 0.05):
                iss.append(f"box/box: {boxes[i]['name']} x {boxes[j]['name']}")
    for b in boxes:
        for s in SEGS:
            if _seg_hits((b["rect"][0] + 0.3, b["rect"][1] + 0.3, b["rect"][2] - 0.3, b["rect"][3] - 0.3),
                         s["p"], s["q"]):
                iss.append(f"line through box: {s['name']} x {b['name']}")
    if name_size < MIN_TITLE:
        iss.append(f"作品名字号 {name_size} < {MIN_TITLE}")
    for it in solids:
        if "native_dpi" in it and it["dpi"] < MIN_DPI - 0.001:
            iss.append(f"print resolution below {MIN_DPI} dpi: {it['name']}")
    for _, _, rows in STAGES:
        if any(len(row) > 18 for row in rows):
            iss.append(f"stage caption too long: {rows}")
    for _, title, desc, _ in (*MODES, *PATH_CELLS):
        if len(desc) > 18:
            iss.append(f"caption too long: {title}")
    return iss


# ================================================================ 输出
def build_content() -> tuple[bytes, float]:
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=(PAGE_W, PAGE_H), initialFontName=F_REG, initialFontSize=8)
    c.setTitle("WickMind 小灯 决赛海报")
    c.setAuthor("")
    P = Poster(c)
    # 设计区上沿横线（照第 1 页标注的深蓝线位置，用墨色）
    P.rect(GRAY[0], RULE[0], GRAY[2], RULE[1], fill=INK)
    name_size = layout_name(P)
    # 核心区用游戏版奶油底。
    P.rect(FX0, Y0, FX1, YC1, fill=BG)
    layout_hero(P)
    layout_stages(P)
    layout_modes_and_path(P)
    layout_noncore(P)
    frames(P)
    c.showPage()
    c.save()
    return buf.getvalue(), name_size


def merge(content: bytes):
    tpl = PdfReader(str(TEMPLATE))
    page = tpl.pages[1]
    for k in ("/PieceInfo", "/LastModified"):
        if k in page:
            del page[k]
    page.merge_page(PdfReader(io.BytesIO(content)).pages[0])
    w = PdfWriter()
    w.add_page(page)
    w.add_metadata({"/Title": "WickMind 小灯——决赛海报", "/Producer": "make_poster_v3.py (reportlab + pypdf)"})
    w.compress_identical_objects(remove_duplicates=True, remove_unreferenced=True)
    with open(OUT_PDF, "wb") as f:
        w.write(f)


def render_preview():
    stem = OUT_PNG.with_suffix("")
    dpi = round(4200 / PAGE_H * 72)
    subprocess.run([str(POPPLER / "pdftoppm"), "-r", str(dpi), "-png", "-singlefile", str(OUT_PDF), str(stem)],
                   check=True)


def main():
    global F_REG, F_BOLD
    F_REG, F_BOLD = ensure_fonts()
    content, name_size = build_content()
    merge(content)
    render_preview()
    print(f"grid: FX0={FX0:.2f} FX1={FX1:.2f} Y0={Y0:.2f} YA1={YA1:.2f} YB1={YB1:.2f} YC1={YC1:.2f} "
          f"YN0={YN0:.2f} YN1={YN1:.2f} COL4={[round(v, 2) for v in COL4]} COL5={[round(v, 2) for v in COL5]}")
    print(f"作品名字号 {name_size:.2f} pt")
    for it in ITEMS:
        if it["kind"] == "image" and it["name"] != "qr":
            r = it["rect"]
            print(f"  img {it['name']:<9} {r[2] - r[0]:6.1f}×{r[3] - r[1]:5.1f} pt  crop {it['px']:>10}  "
                  f"原图 {it['native_dpi']:.1f} / 嵌入 {it['dpi']:.1f} dpi@成品  {it['src']}")
    print(f"pdf {OUT_PDF.stat().st_size / 1e6:.1f} MB -> {OUT_PDF.name}; preview -> {OUT_PNG.name}")
    iss = checks(name_size)
    if iss:
        print("layout issues:")
        for s in iss:
            print("  -", s)
        raise SystemExit(1)
    else:
        print("layout issues: none")


if __name__ == "__main__":
    main()
