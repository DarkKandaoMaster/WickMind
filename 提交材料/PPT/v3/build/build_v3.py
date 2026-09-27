"""WickMind 答辩 PPT 第 3 版：18 页 → ../WickMind-答辩PPT-v3.pptx，渲染到 build/_render/（拼图 v3_montage.png）。

    python build/build_v3.py [--no-render]

页面文字（标题 / 主句 / 要点 / 讲者备注）直接从 ../spec.md 解析，保证与 spec 一字不差；
图中文字（小标签、标注、耗时胶囊、公式）按 spec 写在本文件里。
示意图 PNG 在 ../diagrams/ 下，存在就插入，不存在画同尺寸虚线占位卡并打印提示。
截图标注坐标一律用原图像素（2160×1350），由 Shot.to() 换算到页面英寸。
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from deck import *  # noqa: E402,F403
from deck import _LINE_FACTOR  # noqa: E402
from lxml import etree  # noqa: E402
from pptx.oxml.ns import qn  # noqa: E402
from render import montage, to_pdf, to_pngs  # noqa: E402

HERE = Path(__file__).parent
SHOTS = ROOT / "提交材料" / "截图"
DIAG = V3 / "diagrams"
OUT = V3 / "WickMind-答辩PPT-v3.pptx"
RENDER_DIR = HERE / "_render"

GLOW_LINE = 1.5          # 标注框描边 pt
MAIN_SIZE = 20           # 主句字号
BUL_SIZE = 16            # 要点字号


# ---------------------------------------------------------------- 解析 spec
def parse_spec() -> dict[int, dict]:
    src = (V3 / "spec.md").read_text(encoding="utf-8")
    src = src.split("## 讲稿全文")[0]
    pages: dict[int, dict] = {}
    for m in re.finditer(r"^## 第 (\d+) 页 · .*?$(.*?)(?=^## |\Z)", src, re.S | re.M):
        n, body = int(m.group(1)), m.group(2)
        title = re.search(r"- \*\*标题\*\*：(.+)", body).group(1).strip()
        main = re.search(r"- \*\*主句\*\*：(.+)", body).group(1).strip()
        bl = re.search(r"- \*\*要点\*\*：(.*?)\n(?=- \*\*)", body, re.S).group(1)
        items = [x.strip() for x in re.findall(r"^\s+- (.+)$", bl, re.M)]
        note = re.search(r"- \*\*讲者备注\*\*（[^）]*）：(.+)", body).group(1).strip()
        pages[n] = {"title": title, "main": main, "bullets": items, "notes": note}
    assert len(pages) == 18, f"spec 解析到 {len(pages)} 页"
    return pages


P = parse_spec()


# ---------------------------------------------------------------- 小工具
def _alpha_fill(shape, alpha: float) -> None:
    clr = shape.fill._xPr.find(qn("a:solidFill")).find(qn("a:srgbClr"))
    etree.SubElement(clr, qn("a:alpha"), val=str(int(alpha * 100000)))


def lead(s, x, y, w, t: str, size: float = MAIN_SIZE) -> float:
    """主句（衬线）。放不下一行时只在 ，；、 之后断行。返回底部 y。"""
    if measure(t, size, w, font=SERIF)[0] > 1:
        chunks = [c for c in re.split(r"(?<=[，；、])", t) if c]
        if all(measure(c, size, w, font=SERIF)[0] == 1 for c in chunks):
            lines = [""]
            for c in chunks:
                if lines[-1] and measure(lines[-1] + c, size, w, font=SERIF)[0] > 1:
                    lines.append(c)
                else:
                    lines[-1] += c
            t = "\n".join(lines)
    _, h = measure(t, size, w, font=SERIF, line_spacing=1.15)
    text(s, x, y, w, h + 0.04, t, size=size, serif=True, color="ink", line_spacing=1.15)
    return y + h + 0.04


def left_column(s, box: Box, w: float, pg: dict, top: float = 0.15) -> float:
    y = lead(s, box.x, box.y + top, w, pg["main"])
    if pg["bullets"]:
        y = bullets(s, box.x, y + 0.45, w, pg["bullets"], size=BUL_SIZE, gap=0.3)
    return y


def top_block(s, box: Box, pg: dict) -> float:
    """满宽图示页：主句一行 + 要点一行三条横排。返回下一块的 y。"""
    y = lead(s, box.x, box.y, box.w, pg["main"])
    if pg["bullets"]:
        cols = Box(box.x, y + 0.2, box.w, 0.4).cols(len(pg["bullets"]), gap=0.4)
        bots = [bullets(s, c.x, c.y, c.w, [b], size=BUL_SIZE) for c, b in zip(cols, pg["bullets"])]
        y = max(bots)
    return y


def diagram(s, name: str, x, y, w, h) -> None:
    png = DIAG / name
    if png.exists():
        image(s, png, x, y, w=w, h=h, frame=False, shadow=False)
    else:
        card(s, x, y, w, h, fill=None, line="faint", dash=True, line_w=1)
        text(s, x, y + h / 2 - 0.2, w, 0.4, f"示意图待插入：{name}", size=14, color="faint", align="center",
             font=MONO)
        print(f"[v3] 占位：diagrams/{name} 还没有（{w:.1f}×{h:.1f} in）")


class Shot:
    """裁切后的截图 + 原图像素 → 页面英寸换算。"""

    def __init__(self, s, name: str, crop_px, x, y, w=None, h=None, align="center", valign="top"):
        self.s = s
        path = SHOTS / name
        from PIL import Image as _I
        W, H = _I.open(path).size
        l, t, r, b = crop_px
        self.crop = crop_px
        self.box = image(s, path, x, y, w=w, h=h, align=align, valign=valign, radius=True,
                         crop=(l / W, t / H, r / W, b / H))
        pad = 0.1
        self.ix, self.iy = self.box.x + pad, self.box.y + pad
        self.k = (self.box.w - 2 * pad) / (r - l)

    def to(self, px, py) -> tuple[float, float]:
        return self.ix + (px - self.crop[0]) * self.k, self.iy + (py - self.crop[1]) * self.k

    def mark(self, rect_px, note: str | None = None, at=None, side: str | None = None) -> None:
        """暖光圆角描边框；note 用暖光深色小胶囊。at = 胶囊左上角原图像素；side='left_out' = 图框左外侧。"""
        x0, y0 = self.to(rect_px[0], rect_px[1])
        x1, y1 = self.to(rect_px[2], rect_px[3])
        card(self.s, x0, y0, x1 - x0, y1 - y0, fill=None, line="glow", line_w=GLOW_LINE, radius=0.06)
        if not note:
            return
        h = 0.28
        if side == "left_out":
            pill(self.s, self.box.x - 0.1, (y0 + y1) / 2 - h / 2, note, color="glow_deep", fill="glow_soft",
                 line="glow", size=11, h=h, align="right")
        elif side == "below_out":
            w = text_width(note, 11) + 0.28
            pill(self.s, (x0 + x1) / 2 - w / 2, self.box.b + 0.08, note, color="glow_deep", fill="glow_soft",
                 line="glow", size=11, h=h)
        else:
            nx, ny = self.to(*at)
            pill(self.s, nx, ny, note, color="glow_deep", fill="glow_soft", line="glow", size=11, h=h)


def tag(s, x, y, t: str, profile: str | None = None):
    """截图小标签（学段色胶囊）。"""
    if profile:
        return pill(s, x, y, t, color=f"{profile}_deep", fill=f"{profile}_soft", size=11)
    return pill(s, x, y, t, color="ink2", fill="desk", size=11)


def time_pill(s, cx, y, t: str):
    w = text_width(t, 11, font=SANS) + 0.28
    pill(s, cx - w / 2, y, t, color="ink", fill="card", line="frame", size=11)


def img_h(w, crop, pad=0.1):
    return (w - 2 * pad) * (crop[3] - crop[1]) / (crop[2] - crop[0]) + 2 * pad


def img_w(h, crop, pad=0.1):
    return (h - 2 * pad) * (crop[2] - crop[0]) / (crop[3] - crop[1]) + 2 * pad


def mascot_row(s, x, y, size=0.72, gap=0.18):
    for i, p in enumerate(("p1", "p2", "p3", "p4")):
        mascot(s, x + i * (size + gap), y, size, p)


# ---------------------------------------------------------------- 页面
def build() -> Path:
    d = Deck()
    pr = d.prs
    L_W = 4.1          # 截图页左栏宽
    D_W, D_H = 8.2, 5.1  # 右侧示意图画幅

    def page(n):
        s, box = d.page(P[n]["title"])
        notes(s, P[n]["notes"])
        return s, box

    def diagram_right(n, png):
        s, box = page(n)
        lw = box.w - D_W - 0.4
        left_column(s, box, lw, P[n], top=0.35)
        diagram(s, png, box.r - D_W, box.y + (box.h - D_H) / 2, D_W, D_H)

    def diagram_full(n, png, h=4.0):
        s, box = page(n)
        y = top_block(s, box, P[n])
        diagram(s, png, box.x, box.b - h, box.w, h)
        if y > box.b - h - 0.1:
            print(f"[v3] 第 {n} 页文字区与图重叠：{y:.2f} > {box.b - h:.2f}")

    # 1 封面
    s = d._new()
    d._full_bg(s, ASSETS / "cover_bg.png")
    d._logo(s, 0.25, 0.29, 2.42)
    x = 1.19
    text(s, x, 4.02, 7.4, 0.8, P[1]["title"], size=44, bold=True, color="blue", font=SANS)
    text(s, x, 4.84, 7.4, 0.45, P[1]["main"], size=20, color="navy", font=SANS)
    text(s, x, 5.62, 7.0, 0.35, "    ".join(P[1]["bullets"]), size=13, color="navy", font=SANS)
    mascot_row(s, x, 6.12, size=0.78, gap=0.22)
    notes(s, P[1]["notes"])

    # 2 / 3 示意图（右）
    diagram_right(2, "p02_question.png")
    diagram_right(3, "p03_overview.png")
    # 4 / 5 满宽
    diagram_full(4, "p04_architecture.png")
    diagram_full(5, "p05_profiles.png")
    # 6
    diagram_right(6, "p06_orchestration.png")

    # 7 问答截图
    s, box = page(7)
    crop = (700, 300, 1880, 1170)
    h = box.h
    w = img_w(h, crop)
    sh = Shot(s, "chat-free.png", crop, box.r - w, box.y, w=w, h=h)
    tag(s, *sh.to(725, 322), "初中 · 真实生成", "p3")
    sh.mark((740, 885, 1828, 1030), "去上这一节", side="left_out")
    sh.mark((732, 1042, 1828, 1116), "出处", side="left_out")
    left_column(s, box, min(L_W, sh.box.x - box.x - 1.5), P[7], top=0.35)

    # 8 满宽
    diagram_full(8, "p08_retrieval.png")

    # 9 动画：两张并排
    s, box = page(9)
    lw = 3.7
    crop = (1150, 140, 2125, 1330)
    gap = 0.6
    top = box.y + 0.42
    h = box.b - top                 # 撑满内容区高度（约 4.9 in），宽度随之
    w = img_w(h, crop)
    x2 = box.r - w
    x1 = x2 - gap - w
    a = Shot(s, "anim-draft.png", crop, x1, top, w=w, h=h)
    b = Shot(s, "anim-done.png", crop, x2, top, w=w, h=h)
    tag(s, a.box.x, box.y, "生成中 · 草稿", None)
    tag(s, b.box.x, box.y, "成品 · 小学高年级 1.1", "p2")
    text(s, a.box.r, a.box.y + a.box.h / 2 - 0.18, gap, 0.36, "写完 →", size=12, color="glow_deep", bold=True,
         align="center")
    left_column(s, box, min(lw, x1 - box.x - 0.4), P[9], top=0.35)

    # 10 练习与编程
    s, box = page(10)
    crop = (1150, 140, 2125, 1330)
    strip = (440, 122, 1085, 172)
    gap = 0.35
    rx = box.x + lw + 0.45
    w = (box.r - rx - gap) / 2
    strip_h = (w - 0.2) * (strip[3] - strip[1]) / (strip[2] - strip[0])
    top = box.y + 0.42 + strip_h + 0.1
    h = box.b - 0.38 - top
    if img_h(w, crop) < h:
        h = img_h(w, crop)
    w = img_w(h, crop)
    x2 = box.r - w
    x1 = x2 - gap - w
    q = Shot(s, "lesson-quiz.png", crop, x1, top, w=w, h=h)
    c = Shot(s, "chat-codelab.png", crop, x2, top, w=w, h=h)
    # 步骤条小条（同图左上）
    from PIL import Image as _I
    W0, H0 = _I.open(SHOTS / "lesson-quiz.png").size
    image(s, SHOTS / "lesson-quiz.png", q.box.x, box.y + 0.42, w=q.box.w, frame=True, shadow=False, pad=0.05,
          radius=True, crop=(strip[0] / W0, strip[1] / H0, strip[2] / W0, strip[3] / H0))
    tag(s, q.box.x, box.y, "小学高年级 · 闯关练习", "p2")
    tag(s, c.box.x, box.y, "高中 · 编程", "p4")
    c.mark((1196, 968, 1700, 1048))
    time_pill(s, q.box.x + q.box.w / 2, q.box.b + 0.08, "14～22 s 出题")
    time_pill(s, c.box.x + c.box.w / 2, c.box.b + 0.08, "15～18 s 出题")
    left_column(s, box, min(lw, x1 - box.x - 0.4), P[10], top=0.35)

    # 11 绘本、语音、课件（上文下图，左留标注沟）
    s, box = page(11)
    y = top_block(s, box, P[11])
    c1 = (440, 130, 2125, 1330)
    c2 = (1150, 140, 2125, 1330)
    top = y + 0.46
    h = box.b + 0.08 - top          # 图底略低于内容区底（页脚在 7.08 in，不冲突）
    w1, w2 = img_w(h, c1), img_w(h, c2)
    gap = 0.35
    x2 = box.r - w2
    x1 = x2 - gap - w1
    st = Shot(s, "lesson-story-voice.png", c1, x1, top, w=w1, h=h)
    mt = Shot(s, "chat-material.png", c2, x2, top, w=w2, h=h)
    tag(s, st.box.x, top - 0.37, "小学低年级 · 6.2 听故事", "p1")
    tag(s, mt.box.x, top - 0.37, "初中 · 课件", "p3")
    st.mark((450, 1068, 748, 1126), "正在朗读", side="left_out")
    st.mark((528, 1192, 1075, 1278), "按住说话", side="left_out")
    tw = text_width("绘本 29～33 s", 11) + 0.28
    time_pill(s, st.box.r - tw / 2, top - 0.37, "绘本 29～33 s")
    tw = text_width("课件约 30 s", 11) + 0.28
    time_pill(s, mt.box.r - tw / 2, top - 0.37, "课件约 30 s")

    # 12 满宽
    diagram_full(12, "p12_lesson.png")

    # 13 掌握度截图 + 公式卡
    s, box = page(13)
    crop = (440, 0, 2130, 1330)
    h = box.h
    w = img_w(h, crop)
    sh = Shot(s, "lesson-end.png", crop, box.r - w, box.y, w=w, h=h)
    sh.mark((1200, 312, 1350, 412), "4 / 5", at=(1720, 336))
    sh.mark((470, 928, 765, 1026), "0% → 64%", side="left_out")
    sh.mark((1676, 20, 2130, 94), "下一节 1.3", at=(1800, 104))
    fx0, fy0 = sh.to(1290, 890)     # 成绩单第 5 题与底部"不错…/再练一次"之间的空白
    fx1, fy1 = sh.to(2000, 1132)
    fc = card(s, fx0, fy0, fx1 - fx0, fy1 - fy0, fill="card", line="glow", line_w=1, shadow=True)
    _alpha_fill(fc, 0.92)
    text(s, fx0, fy0 + 0.08, fx1 - fx0, 0.42, "m ← m + α(o − m)", size=20, font="Cambria Math", align="center",
         warn=False)
    text(s, fx0, fy0 + 0.55, fx1 - fx0, 0.26, "本节练习 α = 0.8，o = 答对率", size=11, color="muted", align="center")
    left_column(s, box, min(L_W, sh.box.x - box.x - 1.5), P[13], top=0.35)

    # 14 地图与报告（上文下图，左留标注沟）
    s, box = page(14)
    y = top_block(s, box, P[14])
    c1 = (440, 60, 2130, 1330)
    c2 = (680, 130, 1890, 1330)
    top = y + 0.55
    h = box.b - top
    w1, w2 = img_w(h, c1), img_w(h, c2)
    gap = 0.35
    x2 = box.r - w2
    x1 = x2 - gap - w1
    mp = Shot(s, "map.png", c1, x1, top, w=w1, h=h)
    rp = Shot(s, "report.png", c2, x2, top, w=w2, h=h)
    tag(s, mp.box.x, top - 0.4, "学习地图 · 小学高年级", "p2")
    tag(s, rp.box.x, top - 0.4, "学习报告 · 近 7 天", "p2")
    mp.mark((498, 648, 1012, 716), "下一节", side="left_out")
    mp.mark((498, 790, 1012, 852), "建议先学", side="left_out")

    # 15 示意图（右）
    diagram_right(15, "p15_latency.png")
    # 16 满宽 4.3，无要点
    diagram_full(16, "p16_problems.png", h=4.3)
    # 17
    diagram_right(17, "p17_innovation.png")

    # 18 结尾
    s = d._new()
    d._full_bg(s, ASSETS / "cover_bg.png")
    d._logo(s, 0.25, 0.29, 2.42)
    text(s, x, 4.02, 7.4, 0.8, P[18]["title"], size=40, bold=True, color="blue", font=SANS)
    text(s, x, 4.9, 7.4, 0.45, P[18]["main"], size=20, color="navy", font=SANS)
    mascot_row(s, x, 5.75, size=0.78, gap=0.22)
    notes(s, P[18]["notes"])

    # 匿名：清作者等元数据
    cp = pr.core_properties
    cp.author = ""
    cp.last_modified_by = ""
    cp.title = "WickMind"
    cp.subject = ""
    cp.keywords = ""
    cp.comments = ""
    cp.category = ""
    return d.save(OUT)


def render_all(pptx: Path) -> Path:
    RENDER_DIR.mkdir(parents=True, exist_ok=True)
    pdf = to_pdf(pptx, RENDER_DIR)
    pngs = to_pngs(pdf, RENDER_DIR, 110)
    return montage(pngs, RENDER_DIR / "v3_montage.png", cols=3)


if __name__ == "__main__":
    out = build()
    if "--no-render" not in sys.argv:
        m = render_all(out)
        print("MONTAGE", m)
