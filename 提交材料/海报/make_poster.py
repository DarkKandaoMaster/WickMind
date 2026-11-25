# -*- coding: utf-8 -*-
"""WickMind 决赛海报（作品展示用）生成脚本。

做法：
  1. 先定网格骨架（马赛克：面板共用边、每条边只画一次、直角），坐标全部由下面的常量算出；
  2. reportlab 画内容层（矢量 PDF，页面尺寸同模板，背景透明，中文字体子集内嵌，截图按原分辨率内嵌）；
  3. pypdf 把内容层叠到主办方模板第 2 页上 -> WickMind-海报.pdf；pdftoppm 出预览 PNG；
  4. 每次都跑碰撞检查，最后一行打印 `layout issues: none` 才算过。

坐标约定：单位 pt，原点在页面左上角、y 向下（画的时候再翻成 PDF 坐标）。
成品比例 1:10（模板浅灰区宽 425.28 pt = 1.5 m），所以 1 pt ≈ 3.53 mm 成品尺寸。

运行：
  $env:PYTHONIOENCODING='utf-8'
  D:/Programs/DevEnvironments/Anaconda/anaconda3/envs/myenv/python.exe 提交材料/海报/make_poster.py
第一次运行会把 Noto Sans SC 可变字体实例化成常规 / 粗体两个静态 TTF，缓存在 _build/（约 30 s）。
"""
from __future__ import annotations

import io
import subprocess
import sys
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
SHOTS = ROOT / "docs" / "决赛" / "截图-比赛版"
BUILD = HERE / "_build"
OUT_PDF = HERE / "WickMind-海报.pdf"
OUT_PNG = HERE / "WickMind-海报-预览.png"
POPPLER = Path(sys.executable).parent / "Library" / "bin"
VF_FONT = Path("C:/Windows/Fonts/NotoSansSC-VF.ttf")

# ---------------------------------------------------------------- 模板实测（pdftoppm 300 dpi 渲染后逐像素量）
PAGE_W, PAGE_H = 453.543, 680.315
GRAY = (14.16, 89.52, 439.44, 650.64)      # 第 2 页浅灰底板（=1.5 m 宽的设计区 + 作品名行）
NAME_IN = (74.20, 98.20, 345.40, 120.00)   # 作品名黑框的内沿（边框 0.8 pt）
RULE = (127.68, 130.56)                    # 第 1 页作品名行下的深蓝横线（设计区上沿）
CORE_LINE = 514.6                          # 第 1 页 1.36 m / 0.48 m 分界虚线中线

# ---------------------------------------------------------------- 颜色（frontend/src/app/globals.css）
INK = HexColor("#16213B")      # 主文字、标题条、外框
INK2 = HexColor("#5A6478")     # 次要文字、连线
BG = HexColor("#F4F6F9")       # 方格纸底
GRID = HexColor("#D3D9E3")     # 方格线
PANEL = HexColor("#FFFFFF")    # 文字格底
LINE = HexColor("#C7CED9")     # 格子分隔线 / 截图描边（btn-line）
AMBER = HexColor("#D9962B")    # 唯一强调色
AMBER_SOFT = HexColor("#FBEFD6")
ON_INK2 = HexColor("#C9D1E0")  # 墨色底上的次文字
ON_INK_LINE = HexColor("#3B4760")
WHITE = HexColor("#FFFFFF")
# 吉祥物自身配色（frontend/src/components/mascot.tsx）
FLAME, INNER, FACE = HexColor("#F5AE39"), HexColor("#FFE196"), HexColor("#392A1E")

# ---------------------------------------------------------------- 字号（pt；成品 = ×3.53 mm）
FS_NAME = 13.0      # 作品名（≈4.6 cm）
FS_SLOGAN = 20.0    # 标语（两行大字）
FS_HEAD = 11.0      # 区块标题（≥11 pt ≈ 3.9 cm）
FS_NUM = 18.0       # 硬数字
FS_NUMLAB = 7.0     # 数字后面的单位
FS_STAGE = 6.0      # 学段说明（两行）
FS_CAP_MAX = 6.2    # 六宫格说明（一行，全图统一取能放下的最大字号）
FS_CELL = 7.5       # 格子标题
FS_BODY = 4.6       # 说明正文（≈1.6 cm）
FS_SMALL = 5.4      # 技术栈、网址（≈1.9 cm），下限 3.4
MIN_BODY, MIN_TITLE = 3.4, 11.0

# ---------------------------------------------------------------- 骨架网格
FX0, FX1 = GRAY[0] + 6.0, GRAY[2] - 6.0            # 设计区左右边（左右各留 6 pt 浅灰边）
FW = FX1 - FX0                                      # 413.28
COL4 = [FX0 + FW * i / 4 for i in range(5)]         # 4 等分列：六宫格 3 列 + 个性化路径 1 列
COL5 = [FX0 + FW * i / 5 for i in range(6)]         # 5 等分列：学段区
XD = COL4[3]                                        # 个性化路径列 / 在线体验列的左边

HEAD_H = 14.0       # 区块标题条
CAP_H = 14.0        # 六宫格说明条
LAB_H = 27.0        # 学段列说明条
PAD = 3.0           # 截图与格子的间距

Y0 = RULE[1] + 3.5                                  # 核心区上沿
YA1 = Y0 + 52.0                                     # 定位条
YB1 = YA1 + 120.0                                   # 学段自适应
YC1 = CORE_LINE - 1.6                               # 六种学习方式 + 个性化路径（到 1.36 m 线为止）
YN0 = CORE_LINE + 1.6                               # 非核心区（0.48 m，可能被桌椅挡住）
YN1 = GRAY[3] - 4.0
STACK_H = 14.0

X_MASCOT = FX0 + 44.0                               # 定位条：吉祥物 | 标语 | 数字
X_NUM = None                                        # 由标语宽度算（见 layout_hero）

GRID_STEP = 5.669   # 方格 = 成品 2 cm

# ---------------------------------------------------------------- 截图（裁切焦点按原图像素）
#   cover：焦点框按格子比例向外扩（扩不动才缩，缩了算 layout issue）；contain：整张放进格子居中
SHOT = {
    "selector": (str(Path(__file__).parent / "素材-v1修" / "高中-选择学段教材-去大学.png"), (287, 14, 938, 676), "cover"),
    "p1": ("小学低年级/21-手机-节页.png", (0, 0, 750, 700), "cover"),
    "p2": ("小学高年级/21-手机-节页.png", (0, 0, 750, 700), "cover"),
    "p3": ("初中/21-手机-节页.png", (0, 0, 750, 700), "cover"),
    "p4": ("高中/21-手机-节页.png", (0, 0, 750, 700), "cover"),
    "qa": ("高中/12-问小灯-出处.png", (1588, 688, 2122, 1218), "contain"),
    "anim": ("预制动画-how-machines-learn.png", (0, 0, 900, 780), "contain"),
    "story": (str(Path(__file__).parent / "素材-v2" / "p1-绘本-第2页.png"), (0, 10, 1960, 1540), "cover"),
    "quiz": ("练习-预览-4-结算页.png", (0, 0, 720, 560), "contain"),
    "code": (str(Path(__file__).parent / "素材-v2" / "编程-判题结果.png"), (0, 10, 1960, 1540), "cover"),
    "material": ("初中/11-资料.png", (37, 370, 1000, 1134), "cover"),
    "graph": ("小学高年级/13-知识图谱.png", (990, 240, 2130, 1145), "cover"),
    "progress": ("小学高年级/16-我的进度.png", (195, 240, 1367, 1172), "cover"),
}
# 截断处理：裁切边正好切在一行字中间的截图，底边渐隐到白（(渐隐高度, 底部全白高度)，占裁切高度的比例）
FADE_BOTTOM = {"p1": (0.07, 0.02), "p2": (0.07, 0.02), "p3": (0.055, 0.04), "p4": (0.055, 0.04)}
# 源图里滚出去半截的残片，用白块盖掉（原图像素 x0, y0, x1, y1）
PATCH = {"code": [(4, 117, 1956, 210)],
         "selector": [(0, 0, 287, 4000), (938, 0, 4000, 4000)]}   # 面板两侧露出的底层页面

# ---------------------------------------------------------------- 文案（数字以 AGENTS.md「现状」为准）
TITLE = "WickMind 小灯——学段自适应的 AI 学习助教"
SLOGAN_LINES = ["从小学到高中", "跟着你的课本学"]
SLOGAN_MARK = "你的课本"
NUMBERS = [("4", "个学段"), ("25", "本教材"),
           ("54", "个 AI 知识点"), ("6", "种学习方式")]
FLOW = ["选学段", "教材版本", "册", "单元", "课"]
STAGES = [  # (截图键, 名称, 说明)
    ("selector", "选学段与教材", "高中 6 个版本\n换教材，进度不丢"),
    ("p1", "小学低年级", "听故事 › 小练习 › 小结\n按住说话"),
    ("p2", "小学高年级", "讲一讲 › 看动画 ›\n闯关练习 › 小结"),
    ("p3", "初中", "讲一讲 › 看动画 ›\n练习 › 小结"),
    ("p4", "高中", "讲一讲 › 写代码 ›\n练习 › 小结"),
]
MODES = [  # (截图键, 标题, 说明)
    ("qa", "问答", "回答带课本出处"),
    ("anim", "讲解动画", "自动讲，带字幕配音"),
    ("story", "绘本", "现编故事，配插图"),
    ("quiz", "闯关练习", "连击、星级、错题再练"),
    ("code", "编程判题", "写 Python，自动判题"),
    ("material", "讲义 / 课件", "生成 Word 和 PPT"),
]
PATH_CELLS = [
    ("graph", "知识图谱", "推荐下一步，附理由"),
    ("progress", "我的进度", "掌握度、日历、徽章"),
]
ARCH_SERVICES = [
    "RAG 检索 · 教材出处",
    "课程包：学段 / 教材 / 知识点",
    "编译判题沙盒",
    "本地语音识别 · 朗读",
    "大模型 · 生图 · 语音合成",
]
ARCH_NOTE = "加学段、加教材只改配置，不改代码"
STACK = "技术栈  Next.js · TypeScript  ｜  FastAPI · MySQL  ｜  numpy 向量检索  ｜  funasr  ｜  GCC"
URL = "https://47.97.245.232/"


# ================================================================ 字体
def ensure_fonts() -> tuple[str, str]:
    """把 Noto Sans SC 可变字体实例化成 Regular(400) / Bold(700) 静态 TTF（reportlab 不认可变字体）。"""
    BUILD.mkdir(exist_ok=True)
    out = {}
    for w, style in ((400, "Regular"), (700, "Bold")):
        p = BUILD / f"NotoSansSC-{style}.ttf"
        if not p.exists():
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


NO_LINE_START = set("，。；：、！？）》」』’”…·›")


def wrap(s: str, size: float, maxw: float, bold: bool = False) -> list[str]:
    if "\n" in s:
        return [ln for part in s.split("\n") for ln in wrap(part, size, maxw, bold)]
    lines, cur = [], ""
    for ch in s:
        if tw(cur + ch, size, bold) <= maxw or not cur:
            cur += ch
            continue
        if ch in NO_LINE_START:            # 标点不放行首：带上前一个字一起换行
            lines.append(cur[:-1])
            cur = cur[-1] + ch
        else:
            lines.append(cur.rstrip())
            cur = ch.lstrip() if ch == " " else ch
    if cur:
        lines.append(cur)
    return lines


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
    def image(self, key, area, cell, core=True):
        rel, focus, mode = SHOT[key]
        im = Image.open(SHOTS / rel).convert("RGB")
        W, H = im.size
        for box in PATCH.get(key, ()):
            im.paste((255, 255, 255), box)
        ax0, ay0, ax1, ay1 = area
        aw, ah = ax1 - ax0, ay1 - ay0
        aspect = aw / ah
        fx0, fy0, fx1, fy1 = focus
        if mode == "contain":
            crop = im.crop(focus)
            s = min(aw / crop.width, ah / crop.height)
            dw, dh = crop.width * s, crop.height * s
            dx0, dy0 = ax0 + (aw - dw) / 2, ay0 + (ah - dh) / 2
            self.rect(ax0, ay0, ax1, ay1, fill=PANEL)
            frame = (ax0, ay0, ax1, ay1)
        else:
            fw, fh = fx1 - fx0, fy1 - fy0
            if fw / fh < aspect:                       # 要更宽
                nw = fh * aspect
                if nw > W:
                    ISSUES.append(f"crop {key}: focus cut (need width {nw:.0f} > {W})")
                    nw, nh = W, W / aspect
                    cy = (fy0 + fy1) / 2
                    fy0, fy1 = cy - nh / 2, cy + nh / 2
                cx = (fx0 + fx1) / 2
                fx0, fx1 = cx - nw / 2, cx + nw / 2
            else:                                      # 要更高
                nh = fw / aspect
                if nh > H:
                    ISSUES.append(f"crop {key}: focus cut (need height {nh:.0f} > {H})")
                    nh, nw = H, H * aspect
                    cx = (fx0 + fx1) / 2
                    fx0, fx1 = cx - nw / 2, cx + nw / 2
                cy = (fy0 + fy1) / 2
                fy0, fy1 = cy - nh / 2, cy + nh / 2
            # 平移进图内
            if fx0 < 0:
                fx1, fx0 = fx1 - fx0, 0
            if fx1 > W:
                fx0, fx1 = fx0 - (fx1 - W), W
            if fy0 < 0:
                fy1, fy0 = fy1 - fy0, 0
            if fy1 > H:
                fy0, fy1 = fy0 - (fy1 - H), H
            crop = im.crop((round(fx0), round(fy0), round(fx1), round(fy1)))
            dx0, dy0, dw, dh = ax0, ay0, aw, ah
            frame = (ax0, ay0, ax1, ay1)
        if key in FADE_BOTTOM:
            span, solid = FADE_BOTTOM[key]
            fh, sh = round(crop.height * span), round(crop.height * solid)
            ramp = [round(255 * min(1.0, i / max(1, fh - sh)) ** 1.5) for i in range(fh)]
            mask = Image.new("L", (1, fh))
            mask.putdata(ramp)
            crop.paste((255, 255, 255), (0, crop.height - fh, crop.width, crop.height),
                       mask.resize((crop.width, fh)))
        self.c.drawImage(ImageReader(crop), dx0, Y(dy0 + dh), width=dw, height=dh)
        self.rect(*frame, stroke=LINE, lw=0.5)
        ITEMS.append({"kind": "image", "rect": (dx0, dy0, dx0 + dw, dy0 + dh), "cell": cell,
                      "name": key, "core": core,
                      "px": f"{crop.width}x{crop.height}", "src": rel,
                      "dpi": crop.width / (dw * 10 / 72)})   # 成品尺寸下的 dpi

    def cell(self, x0, y0, x1, y1, fill=None):
        if fill is not None:
            self.rect(x0, y0, x1, y1, fill=fill)
        return (x0, y0, x1, y1)

    # ---- 方格纸
    def grid(self, x0, y0, x1, y1):
        c = self.c
        c.saveState()
        p = c.beginPath()
        p.rect(x0, Y(y1), x1 - x0, y1 - y0)
        c.clipPath(p, stroke=0, fill=0)
        c.setFillColor(BG)
        c.rect(x0, Y(y1), x1 - x0, y1 - y0, stroke=0, fill=1)
        c.setStrokeColor(GRID)
        c.setLineWidth(0.25)
        x = x0
        while x <= x1:
            c.line(x, Y(y0), x, Y(y1))
            x += GRID_STEP
        y = y0
        while y <= y1:
            c.line(x0, Y(y), x1, Y(y))
            y += GRID_STEP
        c.restoreState()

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
        c.setFillColor(ON_INK_LINE)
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
def header_band(P: Poster, x0, x1, y0, num, title, core=True):
    P.rect(x0, y0, x1, y0 + HEAD_H, fill=INK)
    cell = (x0, y0, x1, y0 + HEAD_H)
    top = y0 + (HEAD_H - FS_HEAD) / 2
    w = P.text(x0 + 5, top, num, FS_HEAD, bold=True, color=AMBER, cell=cell, role="title", core=core)
    P.text(x0 + 5 + w + 4, top, title, FS_HEAD, bold=True, color=WHITE, cell=cell, role="title", core=core)
    return cell


def layout_name(P: Poster):
    x0, y0, x1, y1 = NAME_IN
    size = FS_NAME
    while tw(TITLE, size, True) > (x1 - x0) - 10:
        size -= 0.25
    P.text(x0 + 5, y0 + (y1 - y0 - size) / 2 + 0.3, TITLE, size, bold=True, color=INK, cell=NAME_IN,
           role="title", name="作品名")
    return size


def layout_hero(P: Poster):
    """定位条：吉祥物 | 标语（两行大字）| 2×2 数字格（数字 + 单位同一行）。"""
    P.mascot((FX0 + X_MASCOT) / 2, (Y0 + YA1) / 2 + 1, 40)
    fs, gap = FS_SLOGAN, 3.0
    xt = X_MASCOT + 4
    sw = max(tw(t, fs, True) for t in SLOGAN_LINES)
    x_num = xt + sw + 12
    cell_s = (X_MASCOT, Y0, x_num, YA1)
    top0 = Y0 + (YA1 - Y0 - (len(SLOGAN_LINES) * fs + (len(SLOGAN_LINES) - 1) * gap)) / 2
    for k, t in enumerate(SLOGAN_LINES):
        top = top0 + k * (fs + gap)
        if SLOGAN_MARK in t:   # 琥珀色"荧光笔"：只标一个词，压在下半部
            i = t.index(SLOGAN_MARK)
            mx0 = xt + tw(t[:i], fs, True)
            mx1 = mx0 + tw(SLOGAN_MARK, fs, True)
            P.rect(mx0 - 0.5, top + fs * 0.55, mx1 + 0.5, top + fs * 1.02, fill=AMBER, alpha=0.45)
        P.text(xt, top, t, fs, bold=True, color=INK, cell=cell_s, role="title", name=f"标语{k + 1}")
    # 数字格
    xs = [x_num, (x_num + FX1) / 2, FX1]
    ys = [Y0, (Y0 + YA1) / 2, YA1]
    P.rect(x_num, Y0, FX1, YA1, fill=PANEL)
    for k, (num, lab) in enumerate(NUMBERS):
        cx0, cx1 = xs[k % 2], xs[k % 2 + 1]
        cy0, cy1 = ys[k // 2], ys[k // 2 + 1]
        cell = (cx0, cy0, cx1, cy1)
        top = cy0 + (cy1 - cy0 - FS_NUM) / 2
        P.rect(cx0 + 6, top + FS_NUM * 0.12, cx0 + 6 + 1.8, top + FS_NUM * 0.98, fill=AMBER)
        w = P.text(cx0 + 11, top, num, FS_NUM, bold=True, color=INK, cell=cell, name=f"数字{num}")
        P.text(cx0 + 11 + w + 4, top + ASC * (FS_NUM - FS_NUMLAB), lab, FS_NUMLAB, color=INK2, cell=cell)
    # 分隔线（每条只画一次）
    P.line(x_num, Y0, x_num, YA1)
    P.line(xs[1], Y0, xs[1], YA1)
    P.line(x_num, ys[1], FX1, ys[1])
    return x_num


def layout_stages(P: Poster):
    y0 = YA1
    band = header_band(P, FX0, FX1, y0, "01", "学段自适应")
    # 标题条右侧：流程 选学段 → 教材版本 → 册 → 单元 → 课
    fs = 6.0
    parts = []
    for i, w in enumerate(FLOW):
        parts.append((w, WHITE))
        if i < len(FLOW) - 1:
            parts.append((" → ", AMBER))
    total = sum(tw(s, fs, True) for s, _ in parts)
    x = FX1 - 6 - total
    top = y0 + (HEAD_H - fs) / 2
    for s, col in parts:
        x += P.text(x, top, s, fs, bold=True, color=col, cell=band, name=f"流程{s.strip()}")
    yl0 = y0 + HEAD_H
    yl1 = yl0 + LAB_H
    for i, (key, name, desc) in enumerate(STAGES):
        x0, x1 = COL5[i], COL5[i + 1]
        lab = P.cell(x0, yl0, x1, yl1, fill=PANEL)
        P.text(x0 + 4, yl0 + 2.6, name, FS_CELL, bold=True, color=INK, cell=lab)
        rows = wrap(desc, FS_STAGE, x1 - x0 - 8)
        if len(rows) > 2:
            ISSUES.append(f"stage label >2 lines: {name}")
        P.lines(x0 + 4, yl0 + 2.6 + FS_CELL + 2.0, rows, FS_STAGE, FS_STAGE * 1.22, color=INK2, cell=lab)
        area = (x0 + PAD, yl1 + PAD, x1 - PAD, YB1 - PAD)
        P.image(key, area, cell=(x0, yl1, x1, YB1))
    for i in range(1, 5):
        P.line(COL5[i], yl0, COL5[i], YB1)
    P.line(FX0, yl1, FX1, yl1)


def cap_size() -> float:
    """六宫格说明字号：所有格子都能一行放下的最大字号（上限 FS_CAP_MAX）。"""
    colw = COL4[1] - COL4[0]
    fs = FS_CAP_MAX
    while fs > FS_BODY and any(tw(d, fs) > colw - 12 - tw(t, FS_CELL, True) for _, t, d in MODES + PATH_CELLS):
        fs -= 0.1
    return fs


def caption(P: Poster, x0, x1, y0, title, desc):
    cell = P.cell(x0, y0, x1, y0 + CAP_H, fill=PANEL)
    tw_ = P.text(x0 + 4, y0 + (CAP_H - FS_CELL) / 2, title, FS_CELL, bold=True, color=INK, cell=cell)
    dx = x0 + 4 + tw_ + 4
    fs = cap_size()
    rows = wrap(desc, fs, x1 - 4 - dx)
    if len(rows) > 1:
        ISSUES.append(f"caption >1 line: {title}")
    # 和标题同一条基线
    P.lines(dx, y0 + (CAP_H - FS_CELL) / 2 + ASC * (FS_CELL - fs), rows, fs, fs * 1.2, color=INK2, cell=cell)


def layout_modes_and_path(P: Poster):
    y0 = YB1
    header_band(P, FX0, XD, y0, "02", "六种学习方式")
    band_c = (FX0, y0, XD, y0 + HEAD_H)
    header_band(P, XD, FX1, y0, "03", "个性化路径")
    P.line(XD, y0 + 2, XD, y0 + HEAD_H - 2, color=ON_INK_LINE, lw=0.6)
    # 语音：输入输出方式，不占工作区格子，标在标题条上
    chip = "语音提问 · 读给我听"
    fs = 5.6
    cw = tw(chip, fs, True)
    cx1 = XD - 6
    cx0 = cx1 - cw - 8
    P.rect(cx0, y0 + 2.6, cx1, y0 + HEAD_H - 2.6, fill=AMBER)
    P.text(cx0 + 4, y0 + (HEAD_H - fs) / 2, chip, fs, bold=True, color=INK, cell=(cx0, y0 + 2.6, cx1, y0 + HEAD_H - 2.6))
    ITEMS.append({"kind": "box", "rect": (cx0, y0 + 2.6, cx1, y0 + HEAD_H - 2.6), "cell": band_c,
                  "name": "语音胶囊", "core": True})
    yr0 = y0 + HEAD_H
    ym = (yr0 + YC1) / 2
    rows = [(yr0, ym), (ym, YC1)]
    for i, (key, title, desc) in enumerate(MODES):
        r, k = divmod(i, 3)
        x0, x1 = COL4[k], COL4[k + 1]
        ry0, ry1 = rows[r]
        caption(P, x0, x1, ry0, title, desc)
        P.image(key, (x0 + PAD, ry0 + CAP_H + PAD, x1 - PAD, ry1 - PAD), cell=(x0, ry0 + CAP_H, x1, ry1))
    for r, (key, title, desc) in enumerate(PATH_CELLS):
        ry0, ry1 = rows[r]
        caption(P, XD, FX1, ry0, title, desc)
        P.image(key, (XD + PAD, ry0 + CAP_H + PAD, FX1 - PAD, ry1 - PAD), cell=(XD, ry0 + CAP_H, FX1, ry1))
    for k in (1, 2, 3):
        P.line(COL4[k], yr0, COL4[k], YC1, color=INK if k == 3 else LINE, lw=0.8 if k == 3 else 0.5)
    P.line(FX0, ym, FX1, ym)
    P.line(FX0, yr0 + CAP_H, FX1, yr0 + CAP_H)
    P.line(FX0, ym + CAP_H, FX1, ym + CAP_H)


def layout_noncore(P: Poster):
    y0 = YN0
    header_band(P, FX0, XD, y0, "04", "技术架构", core=False)
    header_band(P, XD, FX1, y0, "05", "在线体验", core=False)
    P.line(XD, y0 + 2, XD, y0 + HEAD_H - 2, color=ON_INK_LINE, lw=0.6)
    ya0, ya1 = y0 + HEAD_H, YN1 - STACK_H
    arch_cell = (FX0, ya0, XD, ya1)
    P.grid(*arch_cell)
    # --- 架构图：浏览器 → FastAPI → 总线 → 5 个服务；左下是"只改课程包"的说明
    fs_t, fs_b = 7.2, 6.0
    sx0, sx1 = XD - 6 - 112, XD - 6               # 服务列
    n = len(ARCH_SERVICES)
    gap = 3.4
    bh = (ya1 - ya0 - 8 - gap * (n - 1)) / n
    bus_x = sx0 - 10
    centers = []
    for i, s in enumerate(ARCH_SERVICES):
        by0 = ya0 + 4 + i * (bh + gap)
        box = (sx0, by0, sx1, by0 + bh)
        P.rect(*box, fill=PANEL, stroke=LINE, lw=0.5)
        P.rect(sx0, by0, sx0 + 1.4, by0 + bh, fill=INK)
        ITEMS.append({"kind": "box", "rect": box, "cell": arch_cell, "name": f"svc{i}", "core": False})
        P.text(sx0 + 5, by0 + (bh - fs_b) / 2, s, fs_b, color=INK, cell=box, core=False)
        centers.append(by0 + bh / 2)
    # 两个主框
    gap_m = 16.0                                   # 两个主框之间（放双向箭头）
    bw = (bus_x - 10 - (FX0 + 6) - gap_m) / 2      # 主框宽，右边离总线 10 pt
    bx = [(FX0 + 6, FX0 + 6 + bw), (FX0 + 6 + bw + gap_m, FX0 + 6 + 2 * bw + gap_m)]
    mains = [("浏览器 · Next.js", ["界面与代理"]),
             ("FastAPI 编排器", ["按学段选讲法与工具"])]
    # 说明框高度先算出来，两个主框放在它上面的空间里竖直居中
    note_rows = wrap(ARCH_NOTE, fs_b, bx[1][1] - bx[0][0] - 10)
    note_h = len(note_rows) * fs_b * 1.3 + 6
    main_h = 4 + fs_t + 3 + max(len(r) for _, r in mains) * fs_b * 1.45 + 3
    free0, free1 = ya0 + 4, ya1 - 4 - note_h - 4
    mid_y0 = free0 + (free1 - free0 - main_h) / 2
    mid_y1 = mid_y0 + main_h
    for (x0, x1), (t, rows) in zip(bx, mains):
        box = (x0, mid_y0, x1, mid_y1)
        P.rect(*box, fill=PANEL, stroke=INK, lw=0.6)
        ITEMS.append({"kind": "box", "rect": box, "cell": arch_cell, "name": t, "core": False})
        P.text(x0 + 4, mid_y0 + 4, t, fs_t, bold=True, color=INK, cell=box, core=False)
        P.lines(x0 + 4, mid_y0 + 4 + fs_t + 3, rows, fs_b, fs_b * 1.45, color=INK2, cell=box, core=False)
    ym = (mid_y0 + mid_y1) / 2
    # 浏览器 ⇄ FastAPI
    P.line(bx[0][1], ym, bx[1][0], ym, color=INK2, lw=0.6, record="web-api")
    P.arrow_head(bx[1][0], ym, "r")
    P.arrow_head(bx[0][1], ym, "l")
    # FastAPI → 总线 → 各服务
    P.line(bx[1][1], ym, bus_x, ym, color=INK2, lw=0.6, record="api-bus")
    P.line(bus_x, centers[0], bus_x, centers[-1], color=INK2, lw=0.6, record="bus")
    for cy in centers:
        P.line(bus_x, cy, sx0, cy, color=INK2, lw=0.6, record="bus-svc")
        P.arrow_head(sx0, cy, "r")
    # 说明框（琥珀浅底）
    nx0, nx1 = bx[0][0], bx[1][1]
    ny1 = ya1 - 4
    rows = wrap(ARCH_NOTE, fs_b, nx1 - nx0 - 10)
    ny0 = ny1 - (len(rows) * fs_b * 1.3 + 6)
    note = (nx0, ny0, nx1, ny1)
    P.rect(*note, fill=AMBER_SOFT)
    P.rect(nx0, ny0, nx0 + 1.6, ny1, fill=AMBER)
    ITEMS.append({"kind": "box", "rect": note, "cell": arch_cell, "name": "note", "core": False})
    P.lines(nx0 + 6, ny0 + 3, rows, fs_b, fs_b * 1.3, color=INK, cell=note, core=False)
    # --- 技术栈
    st = P.cell(FX0, ya1, XD, YN1, fill=PANEL)
    P.text(FX0 + 5, ya1 + (STACK_H - FS_SMALL) / 2, STACK, FS_SMALL, color=INK2, cell=st, core=False)
    # --- 二维码
    qc = P.cell(XD, ya0, FX1, YN1, fill=PANEL)
    qs = 76.0                                      # 左右也要留够 4 个模块
    qx0 = (XD + FX1) / 2 - qs / 2
    # 二维码 + 网址在格子里竖直居中（上方至少 4 个模块静区，由下面的检查兜底）
    qy0 = max(ya0 + qs / 25 * 4, ya0 + (YN1 - ya0 - (qs + 2.5 + FS_SMALL)) / 2)
    n_mod = P.qr(qx0, qy0, qs, URL)
    quiet = min(qx0 - XD, FX1 - qx0 - qs, qy0 - ya0) / (qs / n_mod)
    if quiet < 4 - 1e-6:
        ISSUES.append(f"QR quiet zone {quiet:.2f} modules < 4")
    ty = qy0 + qs + 2.5
    P.text((XD + FX1) / 2, ty, URL, FS_SMALL, color=INK2, cell=qc, anchor="c", core=False)
    # 分隔线
    P.line(FX0, ya1, XD, ya1)
    P.line(XD, ya0, XD, YN1, color=INK, lw=0.8)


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
    return iss


# ================================================================ 输出
def build_content() -> bytes:
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=(PAGE_W, PAGE_H), initialFontName=F_REG, initialFontSize=8)
    c.setTitle("WickMind 小灯 决赛海报")
    c.setAuthor("")
    P = Poster(c)
    # 设计区上沿横线（照第 1 页标注的深蓝线位置，用墨色）
    P.rect(GRAY[0], RULE[0], GRAY[2], RULE[1], fill=INK)
    name_size = layout_name(P)
    # 核心区底：方格纸
    P.grid(FX0, Y0, FX1, YC1)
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
    w.add_metadata({"/Title": "WickMind 小灯——决赛海报", "/Producer": "make_poster.py (reportlab + pypdf)"})
    w.compress_identical_objects(remove_duplicates=True, remove_unreferenced=True)
    with open(OUT_PDF, "wb") as f:
        w.write(f)


def render_preview():
    stem = OUT_PNG.with_suffix("")
    dpi = round(3000 / PAGE_H * 72)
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
                  f"≈{it['dpi']:.0f} dpi@成品  {it['src']}")
    print(f"pdf {OUT_PDF.stat().st_size / 1e6:.1f} MB -> {OUT_PDF.name}; preview -> {OUT_PNG.name}")
    iss = checks(name_size)
    if iss:
        print("layout issues:")
        for s in iss:
            print("  -", s)
    else:
        print("layout issues: none")


if __name__ == "__main__":
    main()
