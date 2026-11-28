# -*- coding: utf-8 -*-
"""WickMind 决赛海报 v2（11-24）：按"问题 → 方案 → 证据"重排。

和 v1（make_poster.py）的区别：
  - 主角是"同一个问题，四种讲法"：四个 K12 学段的演示账号在本机真实后端问同一个问题，
    回答原文（素材-v2/四种讲法/Q2-*.json）用矢量文字排出来，脚本校验每段摘录都是原文的子串；
  - "一节课怎么上"按学段对齐四列：各学段的上课步骤（pack.yaml 的 lesson_steps）+ 该学段招牌一步的高清截图；
  - "学完知道下一步"：知识图谱 + 我的进度 + 推荐规则；
  - 非核心区：大学学段数字 + 一行技术架构 + 二维码。
公共部分（模板实测坐标、字体实例化、二维码、碰撞检查、回渲染预览）照搬 v1。

坐标约定：单位 pt，原点在页面左上角、y 向下。成品比例 1:10，1 pt ≈ 3.53 mm。

运行：
  $env:PYTHONIOENCODING='utf-8'
  D:/Programs/DevEnvironments/Anaconda/anaconda3/envs/myenv/python.exe 提交材料/海报/make_poster_v2.py [--png-dpi N]
"""
from __future__ import annotations

import io
import json
import re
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
# "中国移动杯Q第二届(1)-…ai" 是 CorelDRAW 存的 .ai，PDF 部分是空页（pypdf 读不到内容流、pdftoppm 渲染全白），
# 不能当底板；"附件3：决赛海报模板.ai" 第 2 页的赛名已经是"第二届"，和 v1 一样用它。
TEMPLATE = ROOT / "通知" / "决赛" / "附件3：决赛海报模版" / "附件3：决赛海报模板.ai"
ASSETS = HERE / "素材-v2"
ANSWERS = ASSETS / "四种讲法"
BUILD = HERE / "_build"
OUT_PDF = HERE / "WickMind-海报-v2.pdf"
OUT_PNG = HERE / "WickMind-海报-v2-预览.png"
POPPLER = Path(sys.executable).parent / "Library" / "bin"
font_dir = Path(os.environ["WINDIR"]) / "Fonts" if os.name == "nt" else Path.home() / "Library/Fonts"
VF_FONT = font_dir / "NotoSansSC-VF.ttf"

# ---------------------------------------------------------------- 模板实测（同 v1，见 NOTES §1）
PAGE_W, PAGE_H = 453.543, 680.315
GRAY = (14.16, 89.52, 439.44, 650.64)
NAME_IN = (74.20, 98.20, 345.40, 120.00)
RULE = (127.68, 130.56)
CORE_LINE = 514.6

# ---------------------------------------------------------------- 颜色（全部取自 frontend/src/app/globals.css）
INK = HexColor("#16213B")
INK2 = HexColor("#5A6478")
BG = HexColor("#F4F6F9")
GRID = HexColor("#D3D9E3")
PANEL = HexColor("#FFFFFF")
LINE = HexColor("#C7CED9")        # --btn-line
LINE_SOFT = HexColor("#EEF1F5")
CHIP = HexColor("#F0F3F8")
AMBER = HexColor("#D9962B")
AMBER_SOFT = HexColor("#FBEFD6")
AMBER_DEEP = HexColor("#7A4F0A")
BRAND = HexColor("#2563EB")
BRAND_DEEP = HexColor("#1D4ED8")
BRAND_SOFT = HexColor("#E8EFFE")
VIOLET_DEEP, VIOLET_SOFT = HexColor("#5B3FC4"), HexColor("#EFEAFD")
ROSE_DEEP, ROSE_SOFT = HexColor("#B4274F"), HexColor("#FDE8EE")
TEAL_DEEP, TEAL_SOFT = HexColor("#0F6F66"), HexColor("#DFF5F2")
ON_INK2 = HexColor("#C9D1E0")
ON_INK_LINE = HexColor("#3B4760")
WHITE = HexColor("#FFFFFF")
FLAME, INNER, FACE = HexColor("#F5AE39"), HexColor("#FFE196"), HexColor("#392A1E")   # mascot.tsx

# ---------------------------------------------------------------- 字号（pt；成品 = ×3.53 mm）
FS_NAME = 13.0
FS_SLOGAN = 15.5
FS_HEAD = 11.0      # 区块标题
FS_Q = 10.5         # 问题
FS_STAGE = 9.5      # 学段名
FS_ANS = 6.0        # 四种讲法的回答正文（下限 5.5）
FS_BODY = 5.0       # 其它正文（下限 5）
FS_SMALL = 4.4      # 技术栈 / URL / 脚注
MIN_ANS, MIN_BODY_ANY, MIN_TITLE = 5.5, 4.4, 11.0

# ---------------------------------------------------------------- 骨架网格
FX0, FX1 = GRAY[0] + 6.0, GRAY[2] - 6.0
FW = FX1 - FX0
COL4 = [FX0 + FW * i / 4 for i in range(5)]
XD = COL4[3]                                       # 非核心区：主栏 | 二维码列

HEAD_H = 14.0
PAD = 3.0
GRID_STEP = 5.669

Y0 = RULE[1] + 3.5                 # 核心区上沿 134.06
HERO_H = 40.0
BAND2_H = 24.0                     # 01 的标题条（标题 + 说明 | 学生的问题）
COLHEAD_H = 19.0                   # 学段头
ANS_H = 97.0                       # 回答区
CITE_H = 13.5                      # 出处
STRIP_H = 15.0                     # 上课步骤 + 说明
SHOT3_H = 83.5                     # 一节课怎么上：截图格高
YC1 = CORE_LINE - 1.6              # 核心区下沿
YN0 = CORE_LINE + 1.6
YN1 = GRAY[3] - 4.0

YH1 = Y0 + HERO_H
YQ0 = YH1                          # 01 标题条上沿
YCH0 = YQ0 + BAND2_H
YA0 = YCH0 + COLHEAD_H
YA1 = YA0 + ANS_H
YS2 = YA1 + CITE_H
YS3B = YS2 + HEAD_H
YS3F = YS3B + STRIP_H
YS3 = YS3F + SHOT3_H
YS4B = YS3 + HEAD_H
SHOT4_H = YC1 - YS4B

# ---------------------------------------------------------------- 截图（素材-v2，DPR 2.5；焦点框按原图像素）
SHOT = {
    "p1": ("p1-绘本-第2页.png", (10, 225, 1940, 1400), "cover"),
    "p2": ("p2-讲解动画-b.png", (20, 140, 1900, 1400), "cover"),
    "p3": ("练习-结算页.png", (10, 125, 1370, 1190), "cover"),
    "p4": ("编程-判题结果.png", (10, 240, 1320, 1545), "cover"),
    "graph": ("知识图谱-p2.png", (0, 380, 3000, 1430), "cover"),
    "progress": ("我的进度-p2.png", (20, 230, 2940, 1320), "cover"),
}

# ---------------------------------------------------------------- 文案
TITLE = "WickMind 小灯——学段自适应的 AI 学习助教"
SLOGAN = "按你的学段讲，扣着你的课本讲"
SLOGAN_MARK = ["学段", "课本"]
VALUE = ("通用 AI 不认识你的课本，也不管你几年级。小灯从小学到大学换着讲法，"
         "回答注明在课本第几页，学过的都记下来，知道下一步学什么。")
NUMBERS = [("5", "个学段 · 小学到大学"), ("25", "本教材 · 6 个版本"),
           ("54 + 73", "AI 知识点 + 数据结构小节"), ("6", "种学习方式")]
QUESTION = "语音助手是怎么听懂我说的话的？"
Q_NOTE = "四个学段的演示账号各问一次 · 回答是系统原文，“……”为省略"

# 四个学段：catalog.yaml（名称 / 年级）、pack.yaml（lesson_steps、max_answer_chars）、syllabus.yaml（speech 的 depth）
STAGES = [
    {"id": "primary-low", "name": "小学低年级", "grades": "1～3 年级", "depth": "体验",
     "fg": ROSE_DEEP, "bg": ROSE_SOFT,
     "steps": ["听故事", "小练习", "小结"], "hit": 0, "shot": "p1",
     "cap": "绘本：插图、朗读都是现生成的"},
    {"id": "primary-high", "name": "小学高年级", "grades": "4～6 年级", "depth": "体验",
     "fg": TEAL_DEEP, "bg": TEAL_SOFT,
     "steps": ["讲一讲", "看动画", "闯关练习", "小结"], "hit": 1, "shot": "p2",
     "cap": "讲解动画打开就讲（取自 6.1 节）"},
    {"id": "junior", "name": "初中", "grades": "7～9 年级", "depth": "原理",
     "fg": VIOLET_DEEP, "bg": VIOLET_SOFT,
     "steps": ["讲一讲", "看动画", "练习", "小结"], "hit": 2, "shot": "p3",
     "cap": "练完结算：掌握度 8% → 66%"},
    {"id": "senior", "name": "高中", "grades": "10～12 年级", "depth": "原理",
     "fg": BRAND_DEEP, "bg": BRAND_SOFT,
     "steps": ["讲一讲", "写代码", "练习", "小结"], "hit": 1, "shot": "p4",
     "cap": "交代码就判题：通过 4 / 5"},
]

# 回答摘录：每段必须是原文（Q2-<stage>-run1.json 的 answer）的子串，段与段之间排成"……"
EXCERPTS = {
    "primary-low": [
        "语音助手会先把你的声音变成文字，再根据文字猜猜你想做什么。比如你说“放儿歌”，它会听成这几个字，再去播放。\n\n"
        "这个过程叫**语音识别**，就是把声音变成文字。说慢一点、周围安静些，它更容易听清哦。\n\n"
        "你想想：导航说“前方右转”，是在听，还是在“说”？",
    ],
    "primary-high": [
        "语音助手大致经过这几步：\n\n"
        "1. **收声音**：麦克风把你的声音变成数字数据。\n"
        "2. **语音识别**：AI 分析声音，猜出你说了哪些字。\n"
        "3. **理解意图**：判断你想做什么，比如“设闹钟”或“查天气”。\n"
        "4. **执行并回答**：完成操作后，把回答的文字变成声音播给你听。",
    ],
    "junior": [
        "语音助手通常分几步处理你的话：\n\n"
        "1. **接收声音**：麦克风把声波转换成数字信号。\n"
        "2. **判断你是否在说话**：",
        "3. **语音识别**：语音识别模型（ASR）根据声音特征，推测最可能的文字。",
        "所以，语音助手不是像人一样直接“听懂”声音，而是把声音转成文字",
    ],
    "senior": [
        "语音助手不是像人一样直接“听懂”声音，而是把声音逐步转换成文字和指令。",
        "1. **检测说话**：麦克风采集声音，端点检测（如 VAD）判断人声从哪里开始、何时结束",
        "3. **语音识别**：识别模型结合**声学模型**（声音特征与语音的对应规律）和**语言模型**"
        "（词语、句子出现的规律）",
    ],
}

FLOW_NOTE = "8.1 语音识别与合成这一节 · 各学段按自己的步骤上，下面是招牌的那一步"
RULES = [
    ("教材里有这一课", "+2"),
    ("已经学过一部分", "+1"),
    ("是卡住的知识点的先修", "+1.5"),
    ("是你常问的方向", "+0.5"),
]
UNI = [("8 章 73 节", "大学《数据结构》"), ("14 道", "编程题，C / C++ / Python"),
       ("35 个", "算法动态演示"), ("5", "个用例 / 题，含隐藏用例")]
ARCH = ["浏览器 Next.js", "FastAPI 编排器", "RAG 检索 · 教材出处", "课程包", "编译判题沙盒",
        "本地语音识别", "大模型 · 生图 · 语音合成"]
ARCH_NOTE = "加学段、加教材只改课程包配置（catalog.yaml 与 packs/），不改代码"
STACK = ("技术栈  Next.js 15 · TypeScript · Tailwind v4 ｜ FastAPI · SQLAlchemy · MySQL 8 ｜ "
         "numpy 向量检索 ｜ funasr ｜ GCC 沙盒")
URL = "https://47.97.245.232/"


# ================================================================ 字体（同 v1）
def ensure_fonts() -> tuple[str, str]:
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
ASC = 0.88


def tw(s: str, size: float, bold: bool = False) -> float:
    return pdfmetrics.stringWidth(s, F_BOLD if bold else F_REG, size)


NO_LINE_START = set("，。；：、！？）》」』’”…·›")
NO_LINE_END = set("（《「『‘“")


def wrap(s: str, size: float, maxw: float, bold: bool = False) -> list[str]:
    if "\n" in s:
        return [ln for part in s.split("\n") for ln in wrap(part, size, maxw, bold)]
    lines, cur = [], ""
    for ch in s:
        if tw(cur + ch, size, bold) <= maxw or not cur:
            cur += ch
            continue
        if ch in NO_LINE_START:
            lines.append(cur[:-1])
            cur = cur[-1] + ch
        else:
            lines.append(cur.rstrip())
            cur = ch.lstrip() if ch == " " else ch
    if cur:
        lines.append(cur)
    return lines


# ---------------------------------------------------------------- 富文本（只认 **粗体**；列表项悬挂缩进）
def parse_bold(s: str) -> list[tuple[str, bool]]:
    out, bold = [], False
    for i, part in enumerate(s.split("**")):
        if part:
            out.append((part, bold))
        bold = not bold
    return out


def rich_wrap(par: str, size: float, maxw: float) -> list[tuple[float, list[tuple[str, bool]]]]:
    """一段 → [(缩进, [(文字, 粗体)…])…]。列表项（"1. " / "• "）的续行缩进到正文起点。"""
    m = re.match(r"^(\d+\. |• )", par)
    hang = tw(m.group(1), size) if m else 0.0
    # 断行单位：连续的西文 / 数字（如 ASR、VAD、16000）是一个整体，其它一个字一个单位
    chars = [(tok, b) for seg, b in parse_bold(par) for tok in re.findall(r"[A-Za-z0-9]+|.", seg)]
    lines, cur, indent = [], [], 0.0

    def width(cs):
        return sum(tw(c, size, b) for c, b in cs)

    for ch, b in chars:
        limit = maxw - indent
        if not cur or width(cur + [(ch, b)]) <= limit:
            cur.append((ch, b))
            continue
        if ch in NO_LINE_START or cur[-1][0] in NO_LINE_END:
            # 标点不放行首（带上前一个单位一起换行）；左括号、左引号不留在行尾（一起带到下一行）
            carry = [cur.pop()] if ch in NO_LINE_START else []
            while cur and cur[-1][0] in NO_LINE_END:
                carry.insert(0, cur.pop())
            lines.append((indent, cur))
            cur = carry + [(ch, b)]
        else:
            lines.append((indent, cur))
            cur = [] if ch == " " else [(ch, b)]
        indent = hang
    if cur:
        lines.append((indent, cur))
    merged = []
    for ind, cs in lines:          # 合并同字重的连续字符
        segs: list[tuple[str, bool]] = []
        for c, b in cs:
            if segs and segs[-1][1] == b:
                segs[-1] = (segs[-1][0] + c, b)
            else:
                segs.append((c, b))
        merged.append((ind, segs))
    return merged


# ================================================================ 画布与记录（碰撞检查用，同 v1 并扩展）
ITEMS: list[dict] = []
SEGS: list[dict] = []
ISSUES: list[str] = []


def Y(y: float) -> float:
    return PAGE_H - y


class Poster:
    def __init__(self, c: canvas.Canvas):
        self.c = c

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

    def segs(self, x, top, segs, size, color=INK, bold_color=None, cell=None, role="body"):
        for s, b in segs:
            x += self.text(x, top, s, size, bold=b, color=(bold_color or color) if b else color,
                           cell=cell, role=role)
        return x

    def image(self, key, area, cell, core=True):
        rel, focus, mode = SHOT[key]
        im = Image.open(ASSETS / rel).convert("RGB")
        W, H = im.size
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
            if fw / fh < aspect:
                nw = fh * aspect
                if nw > W:
                    ISSUES.append(f"crop {key}: focus cut (need width {nw:.0f} > {W})")
                    nw, nh = W, W / aspect
                    cy = (fy0 + fy1) / 2
                    fy0, fy1 = cy - nh / 2, cy + nh / 2
                cx = (fx0 + fx1) / 2
                fx0, fx1 = cx - nw / 2, cx + nw / 2
            else:
                nh = fw / aspect
                if nh > H:
                    ISSUES.append(f"crop {key}: focus cut (need height {nh:.0f} > {H})")
                    nh, nw = H, H * aspect
                    cx = (fx0 + fx1) / 2
                    fx0, fx1 = cx - nw / 2, cx + nw / 2
                cy = (fy0 + fy1) / 2
                fy0, fy1 = cy - nh / 2, cy + nh / 2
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
        self.c.drawImage(ImageReader(crop), dx0, Y(dy0 + dh), width=dw, height=dh)
        self.rect(*frame, stroke=LINE, lw=0.5)
        ITEMS.append({"kind": "image", "rect": (dx0, dy0, dx0 + dw, dy0 + dh), "cell": cell,
                      "name": key, "core": core, "px": f"{crop.width}x{crop.height}", "src": rel,
                      "dpi": crop.width / (dw * 10 / 72), "area": dw * dh})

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

    def mascot(self, cx, cy, size):
        c = self.c
        s = size / 64.0
        c.saveState()
        c.translate(cx - 32 * s, Y(cy - 32 * s))
        c.scale(s, -s)
        k = 0.5523

        def flame(pts_top, r, cyc, color):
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
                      "name": "qr", "core": False, "px": f"{n}x{n} modules", "src": data, "dpi": 0, "area": 0})
        return n

    def box(self, rect, name, cell, core=True):
        ITEMS.append({"kind": "box", "rect": rect, "cell": cell, "name": name, "core": core})


# ================================================================ 数据
def load_answers() -> dict:
    out = {}
    for st in STAGES:
        rec = json.loads((ANSWERS / f"Q2-{st['id']}-run1.json").read_text(encoding="utf-8"))
        if rec["question"] != QUESTION:
            ISSUES.append(f"question mismatch in {st['id']}")
        ans = rec["answer"]
        for chunk in EXCERPTS[st["id"]]:
            if chunk not in ans:
                ISSUES.append(f"excerpt not in original answer ({st['id']}): {chunk[:20]!r}")
        cite = [c for c in rec["citations"] if c.get("kind") == "textbook" and c.get("textbook")]
        if not cite:
            ISSUES.append(f"no textbook citation: {st['id']}")
            cite = [{"textbook": "?", "lesson": "?", "page": None}]
        c = cite[0]
        label = " · ".join(x for x in (c["textbook"], c["lesson"], f"第 {c['page']} 页" if c.get("page") else None) if x)
        plain = ans.replace("**", "")
        n = len(re.sub(r"\s", "", plain))
        out[st["id"]] = {"answer": ans, "cite": label, "chars": n, "textbook_id": rec["user"].get("textbook_id"),
                         "full": len(EXCERPTS[st["id"]]) == 1 and EXCERPTS[st["id"]][0].strip() == ans.strip()}
    return out


def excerpt_paragraphs(stage_id: str, answer: str) -> list[tuple[str, bool]]:
    """摘录 → [(段落, 前面要不要空半行)]。原文的空行排成段间距，单个换行（列表项之间）只换行；
    每段摘录后面只要原文还有内容就加"……"，第一段摘录不是从原文开头开始时前面也加"……"。"""
    chunks = EXCERPTS[stage_id]
    full = answer.strip()
    pars: list[tuple[str, bool]] = []
    for i, ch in enumerate(chunks):
        parts: list[tuple[str, bool]] = []
        pos = full.find(ch.strip())
        starts_par = pos > 0 and full[:pos].endswith("\n\n")      # 这段摘录在原文里是不是新段落的开头
        for bi, block in enumerate(re.split(r"\n\s*\n", ch.strip())):
            for li, line in enumerate(ln for ln in block.split("\n") if ln.strip()):
                parts.append((re.sub(r"^- ", "• ", line), li == 0 and (bi > 0 or (i > 0 and starts_par))))
        if i == 0 and not full.startswith(ch.strip()):
            parts[0] = ("……" + parts[0][0], parts[0][1])
        if not full.endswith(ch.strip()):
            parts[-1] = (parts[-1][0] + "……", parts[-1][1])
        pars.extend(parts)
    return pars


# ================================================================ 各区块
def header_band(P: Poster, x0, x1, y0, num, title, note=None, core=True):
    P.rect(x0, y0, x1, y0 + HEAD_H, fill=INK)
    cell = (x0, y0, x1, y0 + HEAD_H)
    top = y0 + (HEAD_H - FS_HEAD) / 2
    w = P.text(x0 + 5, top, num, FS_HEAD, bold=True, color=AMBER, cell=cell, role="title", core=core)
    w2 = P.text(x0 + 5 + w + 4, top, title, FS_HEAD, bold=True, color=WHITE, cell=cell, role="title", core=core)
    if note:
        fs = 5.2
        avail = x1 - 6 - (x0 + 5 + w + 4 + w2 + 8)
        if tw(note, fs) > avail:
            ISSUES.append(f"band note too long: {note[:12]}")
        P.text(x1 - 6, y0 + (HEAD_H - fs) / 2, note, fs, color=ON_INK2, cell=cell, anchor="r", core=core)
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
    """主视觉：小灯（大）| 标语 + 价值句 | 2×2 数字。"""
    P.rect(FX0, Y0, FX1, YH1, fill=PANEL)
    msize = HERO_H - 2
    P.mascot(FX0 + 4 + msize / 2, (Y0 + YH1) / 2 + 1.5, msize)
    xt = FX0 + 4 + msize * 0.82 + 4
    # 数字格
    x_num = FX1 - 132.0
    cell_t = (xt - 2, Y0, x_num, YH1)
    top = Y0 + 4.0
    # 标语 + 琥珀荧光笔
    for word in SLOGAN_MARK:
        i = SLOGAN.index(word)
        mx0 = xt + tw(SLOGAN[:i], FS_SLOGAN, True)
        mx1 = mx0 + tw(word, FS_SLOGAN, True)
        P.rect(mx0 - 0.5, top + FS_SLOGAN * 0.55, mx1 + 0.5, top + FS_SLOGAN * 1.02, fill=AMBER, alpha=0.45)
    P.text(xt, top, SLOGAN, FS_SLOGAN, bold=True, color=INK, cell=cell_t, role="title", name="标语")
    fs = 6.0
    rows = wrap(VALUE, fs, x_num - xt - 8)
    if len(rows) > 3:
        ISSUES.append("hero value > 3 lines")
    P.lines(xt, top + FS_SLOGAN + 3.6, rows, fs, fs * 1.38, color=INK2, cell=cell_t)
    # 2×2 数字
    xs = [x_num, (x_num + FX1) / 2, FX1]
    ys = [Y0, (Y0 + YH1) / 2, YH1]
    P.rect(x_num, Y0, FX1, YH1, fill=BRAND_SOFT)
    fsn = 11.5
    for k, (num, lab) in enumerate(NUMBERS):
        cx0, cx1 = xs[k % 2], xs[k % 2 + 1]
        cy0, cy1 = ys[k // 2], ys[k // 2 + 1]
        cell = (cx0, cy0, cx1, cy1)
        P.rect(cx0 + 4, cy0 + 2.6, cx0 + 5.6, cy0 + 2.6 + fsn * 0.86, fill=AMBER)
        P.text(cx0 + 10, cy0 + 1.8, num, fsn, bold=True, color=BRAND_DEEP, cell=cell, name=f"数字{num}")
        P.text(cx0 + 4, cy0 + 1.8 + fsn + 1.0, lab, FS_BODY, color=INK2, cell=cell)
    P.line(x_num, Y0, x_num, YH1)
    P.line(xs[1], Y0, xs[1], YH1)
    P.line(x_num, ys[1], FX1, ys[1])


def layout_four_ways(P: Poster, ans: dict):
    # 标题条（加高）：左边 区块标题 + 说明，右边 学生的问题
    band = (FX0, YQ0, FX1, YCH0)
    P.rect(*band, fill=INK)
    top = YQ0 + 3.0
    w = P.text(FX0 + 5, top, "01", FS_HEAD, bold=True, color=AMBER, cell=band, role="title")
    tw2 = P.text(FX0 + 5 + w + 4, top, "同一个问题，四种讲法", FS_HEAD, bold=True, color=WHITE, cell=band,
                 role="title")
    P.text(FX0 + 5, top + FS_HEAD + 2.6, Q_NOTE, FS_BODY, color=ON_INK2, cell=band)
    # 问题：白底块（像一条学生消息）
    fs = 6.0
    chip = "学生问"
    qw = tw(QUESTION, FS_Q, True)
    cw = tw(chip, fs, True)
    qx1 = FX1 - 5
    qx0 = qx1 - (8 + cw + 6 + qw + 8)
    qb = (qx0, YQ0 + 3.5, qx1, YCH0 - 3.5)
    if qx0 < FX0 + 5 + w + 4 + tw2 + 10 or qx0 < FX0 + 5 + tw(Q_NOTE, FS_BODY) + 10:
        ISSUES.append("question box collides with band title")
    P.rect(*qb, fill=PANEL)
    P.rect(qx0, qb[1], qx0 + 1.8, qb[3], fill=BRAND)
    P.box(qb, "question", band)
    P.text(qx0 + 8, (qb[1] + qb[3]) / 2 - fs / 2, chip, fs, bold=True, color=BRAND, cell=qb)
    P.text(qx0 + 8 + cw + 6, (qb[1] + qb[3]) / 2 - FS_Q / 2, QUESTION, FS_Q, bold=True, color=INK, cell=qb,
           name="问题")
    lead = FS_ANS * 1.33
    used = []
    for i, st in enumerate(STAGES):
        x0, x1 = COL4[i], COL4[i + 1]
        a = ans[st["id"]]
        # 学段头
        head = (x0, YCH0, x1, YA0)
        P.rect(*head, fill=st["bg"])
        nw = P.text(x0 + 5, YCH0 + 2.2, st["name"], FS_STAGE, bold=True, color=st["fg"], cell=head)
        P.text(x0 + 5 + nw + 3, YCH0 + 2.2 + FS_STAGE - FS_BODY - 0.4, st["grades"], FS_BODY, color=st["fg"],
               cell=head)
        # 深度标签
        dfs = 5.2
        dw = tw(st["depth"], dfs, True) + 6
        dx1 = x1 - 5
        dbox = (dx1 - dw, YCH0 + 2.6, dx1, YCH0 + 2.6 + 8)
        P.rect(*dbox, fill=PANEL)
        P.box(dbox, f"depth{i}", head)
        P.text(dbox[0] + 3, dbox[1] + (8 - dfs) / 2, st["depth"], dfs, bold=True, color=st["fg"], cell=dbox)
        sub = f"回答全文 {a['chars']} 字"
        P.text(x0 + 5, YCH0 + 2.2 + FS_STAGE + 1.4, sub, FS_BODY, color=INK2, cell=head)
        # 回答
        body = (x0, YA0, x1, YA1)
        P.rect(*body, fill=PANEL)
        maxw = x1 - x0 - 10
        y = YA0 + 4.2
        nlines = 0
        for pi, (par, gap) in enumerate(excerpt_paragraphs(st["id"], a["answer"])):
            if gap:
                y += lead * 0.4
            for ind, segs in rich_wrap(par, FS_ANS, maxw):
                if y + FS_ANS > YA1 - 1.5:
                    ISSUES.append(f"answer overflow: {st['id']} at {''.join(s for s, _ in segs)[:10]!r}")
                    break
                P.segs(x0 + 5 + ind, y, segs, FS_ANS, color=INK, bold_color=INK, cell=body, role="answer")
                y += lead
                nlines += 1
        used.append((st["id"], nlines, round(YA1 - y, 1)))
        # 出处
        cite = (x0, YA1, x1, YS2)
        P.rect(*cite, fill=AMBER_SOFT)
        P.rect(x0, YA1, x0 + 1.6, YS2, fill=AMBER)
        lab = "出处"
        cfs = FS_BODY
        lw_ = P.text(x0 + 5, YA1 + 1.6, lab, cfs, bold=True, color=AMBER_DEEP, cell=cite)
        rows = wrap(a["cite"], cfs, x1 - (x0 + 5 + lw_ + 3) - 4)
        if len(rows) > 2:
            ISSUES.append(f"cite > 2 lines: {st['id']}")
        P.lines(x0 + 5 + lw_ + 3, YA1 + 1.6, rows, cfs, cfs * 1.2, color=INK, cell=cite)
    for k in (1, 2, 3):
        P.line(COL4[k], YCH0, COL4[k], YS2)
    P.line(FX0, YA0, FX1, YA0)
    P.line(FX0, YA1, FX1, YA1)
    return used


def layout_lesson(P: Poster):
    header_band(P, FX0, FX1, YS2, "02", "一节课怎么上", note=FLOW_NOTE)
    for i, st in enumerate(STAGES):
        x0, x1 = COL4[i], COL4[i + 1]
        strip = (x0, YS3B, x1, YS3F)
        P.rect(*strip, fill=PANEL)
        fs = 5.6
        x = x0 + 5
        top = YS3B + 1.8
        for k, s in enumerate(st["steps"]):
            hit = k == st["hit"]
            if hit:
                w = tw(s, fs, True)
                hb = (x - 1.5, top - 1.0, x + w + 1.5, top + fs + 1.0)
                P.rect(*hb, fill=st["bg"])
                P.box(hb, f"hit{i}", strip)
            x += P.text(x, top, s, fs, bold=hit, color=st["fg"] if hit else INK2, cell=strip)
            if k < len(st["steps"]) - 1:
                x += P.text(x, top, " › ", fs, color=INK2, cell=strip)
        if x > x1 - 3:
            ISSUES.append(f"flow too long: {st['id']}")
        rows = wrap(st["cap"], FS_BODY, x1 - x0 - 10)
        if len(rows) > 1:
            ISSUES.append(f"lesson caption > 1 line: {st['id']} {rows}")
        P.lines(x0 + 5, top + fs + 1.6, rows[:1], FS_BODY, FS_BODY * 1.2, color=INK, cell=strip)
        P.image(st["shot"], (x0 + PAD, YS3F + PAD, x1 - PAD, YS3 - PAD), cell=(x0, YS3F, x1, YS3))
    for k in (1, 2, 3):
        P.line(COL4[k], YS3B, COL4[k], YS3)
    P.line(FX0, YS3F, FX1, YS3F)


def layout_next(P: Poster):
    header_band(P, FX0, FX1, YS3, "03", "学完知道下一步", note="知识图谱给推荐路径，每一步写明理由 · 进度页看掌握度、日历、徽章")
    xg1 = FX0 + 150.0
    xp1 = xg1 + 150.0
    P.image("graph", (FX0 + PAD, YS4B + PAD, xg1 - PAD, YC1 - PAD), cell=(FX0, YS4B, xg1, YC1))
    P.image("progress", (xg1 + PAD, YS4B + PAD, xp1 - PAD, YC1 - PAD), cell=(xg1, YS4B, xp1, YC1))
    card = (xp1, YS4B, FX1, YC1)
    P.rect(*card, fill=PANEL)
    x = xp1 + 6
    y = YS4B + 3.4
    P.text(x, y, "推荐路径怎么排", 7.6, bold=True, color=INK, cell=card)
    y += 7.6 + 2.6
    for lab, pts in RULES:
        P.rect(x, y + 0.6, x + 1.4, y + FS_BODY + 0.4, fill=AMBER)
        P.text(x + 4, y, lab, FS_BODY + 0.4, color=INK, cell=card)
        P.text(FX1 - 6, y, pts, FS_BODY + 0.4, bold=True, color=AMBER_DEEP, cell=card, anchor="r")
        y += (FS_BODY + 0.4) * 1.45
    y += 0.5
    P.line(x, y, FX1 - 6, y, color=LINE)
    y += 2.5
    for s in wrap("纯规则，不调模型；换教材，掌握度不丢。", FS_BODY,
                  FX1 - 6 - x):
        P.text(x, y, s, FS_BODY, color=INK2, cell=card)
        y += FS_BODY * 1.35
    if y > YC1 - 2:
        ISSUES.append("rules card overflow")
    P.line(xg1, YS4B, xg1, YC1)
    P.line(xp1, YS4B, xp1, YC1)


def layout_noncore(P: Poster):
    y0 = YN0
    header_band(P, FX0, XD, y0, "04", "大学也能用 · 怎么做到的", core=False)
    header_band(P, XD, FX1, y0, "05", "在线体验", core=False)
    P.line(XD, y0 + 2, XD, y0 + HEAD_H - 2, color=ON_INK_LINE, lw=0.6)
    ya0 = y0 + HEAD_H
    # ---- 大学：数字条
    uh = 38.0
    ucell = (FX0, ya0, XD, ya0 + uh)
    P.rect(*ucell, fill=PANEL)
    n = len(UNI)
    uw = (XD - FX0) / n
    for k, (num, lab) in enumerate(UNI):
        cx0 = FX0 + k * uw
        cell = (cx0, ya0, cx0 + uw, ya0 + uh)
        fsn = 12.0
        ny = ya0 + (uh - (fsn + 3.0 + 5.4)) / 2
        P.rect(cx0 + 5, ny + 0.8, cx0 + 6.6, ny + 0.8 + fsn * 0.86, fill=AMBER)
        P.text(cx0 + 11, ny, num, fsn, bold=True, color=INK, cell=cell, core=False)
        P.text(cx0 + 5, ny + fsn + 3.0, lab, 5.4, color=INK2, cell=cell, core=False)
        if k:
            P.line(cx0, ya0, cx0, ya0 + uh)
    # ---- 一行架构
    yb0 = ya0 + uh
    yb1 = YN1 - 12.0
    acell = (FX0, yb0, XD, yb1)
    P.grid(*acell)
    fs = 5.6
    gap = 7.0
    widths = [tw(s, fs, True) + 7 for s in ARCH]
    total = sum(widths) + gap * (len(ARCH) - 1)
    # 两行：浏览器 ⇄ 编排器 → 五个服务
    row1 = ARCH[:2]
    row2 = ARCH[2:]
    bh = 13.0
    r1y = yb0 + (yb1 - yb0 - (2 * bh + 9)) / 2
    r2y = r1y + bh + 9
    x = FX0 + 6
    boxes1 = []
    for s in row1:
        w = tw(s, fs, True) + 8
        b = (x, r1y, x + w, r1y + bh)
        P.rect(*b, fill=PANEL, stroke=INK, lw=0.6)
        P.box(b, s, acell, core=False)
        P.text(x + 4, r1y + (bh - fs) / 2, s, fs, bold=True, color=INK, cell=b, core=False)
        boxes1.append(b)
        x += w + 16
    ym = r1y + bh / 2
    P.line(boxes1[0][2], ym, boxes1[1][0], ym, color=INK2, lw=0.6, record="web-api")
    P.arrow_head(boxes1[1][0], ym, "r")
    P.arrow_head(boxes1[0][2], ym, "l")
    # 说明（同一行右侧）
    nx0 = boxes1[1][2] + 10
    note_cell = (nx0, r1y, XD - 6, r1y + bh)
    P.rect(*note_cell, fill=AMBER_SOFT)
    P.rect(nx0, r1y, nx0 + 1.4, r1y + bh, fill=AMBER)
    P.box(note_cell, "note", acell, core=False)
    rows = wrap(ARCH_NOTE, FS_SMALL + 0.2, note_cell[2] - nx0 - 7)
    if len(rows) > 2:
        ISSUES.append("arch note > 2 lines")
    lead = (FS_SMALL + 0.2) * 1.2
    P.lines(nx0 + 4.5, r1y + (bh - (len(rows) - 1) * lead - (FS_SMALL + 0.2)) / 2, rows, FS_SMALL + 0.2, lead,
            color=INK, cell=note_cell, core=False)
    # 第二行：服务
    x = FX0 + 6
    api_cx = (boxes1[1][0] + boxes1[1][2]) / 2
    centers = []
    w_avail = XD - 6 - x - 4 * (len(row2) - 1)
    ws = [tw(s, fs) + 8 for s in row2]
    scale = w_avail / sum(ws)
    for s, w in zip(row2, ws):
        w *= scale
        b = (x, r2y, x + w, r2y + bh)
        P.rect(*b, fill=PANEL, stroke=LINE, lw=0.5)
        P.rect(x, r2y, x + 1.2, r2y + bh, fill=INK)
        P.box(b, s, acell, core=False)
        P.text(x + (w - tw(s, fs)) / 2 + 0.6, r2y + (bh - fs) / 2, s, fs, color=INK, cell=b, core=False)
        centers.append(x + w / 2)
        x += w + 4
    # 编排器 → 总线 → 服务
    bus_y = r2y - 3.5
    P.line(api_cx, r1y + bh, api_cx, bus_y, color=INK2, lw=0.6, record="api-bus")
    P.line(centers[0], bus_y, centers[-1], bus_y, color=INK2, lw=0.6, record="bus")
    for cx in centers:
        P.line(cx, bus_y, cx, r2y - 0.01, color=INK2, lw=0.6, record="bus-svc")
    if r2y + bh > yb1 - 2:
        ISSUES.append("arch rows overflow")
    # ---- 技术栈
    st = (FX0, yb1, XD, YN1)
    P.rect(*st, fill=PANEL)
    srows = wrap(STACK, FS_SMALL, XD - FX0 - 10)
    if len(srows) > 1:
        ISSUES.append("stack line wraps")
    P.lines(FX0 + 5, yb1 + (YN1 - yb1 - FS_SMALL) / 2, srows, FS_SMALL, FS_SMALL * 1.35, color=INK2, cell=st,
            core=False)
    P.line(FX0, yb1, XD, yb1)
    P.line(FX0, yb0, XD, yb0)
    # ---- 二维码
    qc = (XD, ya0, FX1, YN1)
    P.rect(*qc, fill=PANEL)
    qs = 76.0
    qx0 = (XD + FX1) / 2 - qs / 2
    block = qs + 2.5 + FS_SMALL + 2.2 + FS_BODY + 1.2
    qy0 = max(ya0 + qs / 25 * 4, ya0 + (YN1 - ya0 - block) / 2)
    n_mod = P.qr(qx0, qy0, qs, URL)
    quiet = min(qx0 - XD, FX1 - qx0 - qs, qy0 - ya0) / (qs / n_mod)
    if quiet < 4 - 1e-6:
        ISSUES.append(f"QR quiet zone {quiet:.2f} modules < 4")
    ty = qy0 + qs + 2.5
    P.text((XD + FX1) / 2, ty, URL, FS_SMALL, color=INK2, cell=qc, anchor="c", core=False)
    ty += FS_SMALL + 2.2
    P.text((XD + FX1) / 2, ty, "演示账号一键进入，五个学段任选", FS_BODY, bold=True, color=INK, cell=qc,
           anchor="c", core=False)
    P.line(XD, ya0, XD, YN1, color=INK, lw=0.8)


def frames(P: Poster):
    for (x0, y0, x1, y1) in ((FX0, Y0, FX1, YC1), (FX0, YN0, FX1, YN1)):
        P.rect(x0, y0, x1, y1, stroke=INK, lw=0.9)


# ================================================================ 碰撞检查（v1 全部规则 + v2 新增）
def _inter(a, b, pad=0.0):
    return (min(a[2], b[2]) - max(a[0], b[0]) > pad) and (min(a[3], b[3]) - max(a[1], b[1]) > pad)


def _inside(a, b, eps=0.01):
    return a[0] >= b[0] - eps and a[1] >= b[1] - eps and a[2] <= b[2] + eps and a[3] <= b[3] + eps


def _seg_hits(r, p, q):
    (x0, y0), (x1, y1) = p, q
    if y0 == y1:
        return r[1] < y0 < r[3] and min(x0, x1) < r[2] and max(x0, x1) > r[0]
    return r[0] < x0 < r[2] and min(y0, y1) < r[3] and max(y0, y1) > r[1]


V1_SHOT_AREA = 97.3 * 76.5      # v1 最大的截图格（六宫格）面积，pt²；v2 每张都不能比它小
MIN_DPI = 100.0


def checks(name_size):
    iss = list(ISSUES)
    texts = [t for t in ITEMS if t["kind"] == "text"]
    solids = [t for t in ITEMS if t["kind"] in ("image", "icon")]
    boxes = [t for t in ITEMS if t["kind"] == "box"]
    for it in ITEMS:
        r = it["rect"]
        if not _inside(r, GRAY):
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
        if t["size"] < MIN_BODY_ANY - 1e-6:
            iss.append(f"font too small {t['size']}: {t['s']!r}")
        if t["role"] == "title" and t["size"] < MIN_TITLE:
            iss.append(f"title font too small {t['size']}: {t['s']!r}")
        if t["role"] == "answer" and t["size"] < MIN_ANS:
            iss.append(f"answer font too small {t['size']}: {t['s']!r}")
        # 4.4 pt 只给技术栈 / URL / 脚注；其它正文 ≥ 5 pt
        if t["size"] < 5.0 - 1e-6 and not (t["s"] in (URL,) or t["s"].startswith("技术栈") or t["s"] in STACK
                                           or t["s"] in ARCH_NOTE):
            iss.append(f"body text < 5 pt: {t['size']} {t['s']!r}")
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
    # v2：截图分辨率与大小
    shots = [s for s in solids if s["kind"] == "image" and s["name"] != "qr"]
    if not 6 <= len(shots) <= 9:
        iss.append(f"screenshot count {len(shots)} not in 6..9")
    for s in shots:
        if s["dpi"] < MIN_DPI:
            iss.append(f"screenshot {s['name']} only {s['dpi']:.0f} dpi")
        if s["area"] < V1_SHOT_AREA:
            iss.append(f"screenshot {s['name']} smaller than v1 cells ({s['area']:.0f} < {V1_SHOT_AREA:.0f} pt²)")
    if name_size < MIN_TITLE:
        iss.append(f"作品名字号 {name_size} < {MIN_TITLE}")
    if SHOT4_H < 50:
        iss.append(f"section 03 too short: {SHOT4_H:.1f}")
    return iss


# ================================================================ 输出
def build_content(ans):
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=(PAGE_W, PAGE_H), initialFontName=F_REG, initialFontSize=8)
    c.setTitle("WickMind 小灯 决赛海报 v2")
    c.setAuthor("")
    P = Poster(c)
    P.rect(GRAY[0], RULE[0], GRAY[2], RULE[1], fill=INK)
    name_size = layout_name(P)
    P.grid(FX0, Y0, FX1, YC1)
    layout_hero(P)
    used = layout_four_ways(P, ans)
    layout_lesson(P)
    layout_next(P)
    layout_noncore(P)
    frames(P)
    c.showPage()
    c.save()
    return buf.getvalue(), name_size, used


def merge(content: bytes):
    tpl = PdfReader(str(TEMPLATE))
    page = tpl.pages[1]
    for k in ("/PieceInfo", "/LastModified"):
        if k in page:
            del page[k]
    page.merge_page(PdfReader(io.BytesIO(content)).pages[0])
    w = PdfWriter()
    w.add_page(page)
    w.add_metadata({"/Title": "WickMind 小灯——决赛海报 v2", "/Producer": "make_poster_v2.py (reportlab + pypdf)"})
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
    ans = load_answers()
    content, name_size, used = build_content(ans)
    merge(content)
    render_preview()
    print(f"grid: Y0={Y0:.2f} YH1={YH1:.2f} YQ0={YQ0:.2f} YCH0={YCH0:.2f} YA0={YA0:.2f} YA1={YA1:.2f} "
          f"YS2={YS2:.2f} YS3B={YS3B:.2f} YS3F={YS3F:.2f} YS3={YS3:.2f} YS4B={YS4B:.2f} YC1={YC1:.2f} "
          f"(SHOT4_H={SHOT4_H:.1f}) YN0={YN0:.2f} YN1={YN1:.2f}")
    print(f"作品名字号 {name_size:.2f} pt")
    for sid, n, left in used:
        a = ans[sid]
        print(f"  answer {sid:<12} {n:2d} 行，余 {left:5.1f} pt；全文 {a['chars']} 字；出处 {a['cite']}")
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
