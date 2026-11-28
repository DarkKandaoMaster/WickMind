"""WickMind 决赛答辩 PPT 第 4 版：一条命令重建。

    python build/build_v4.py [--no-diagrams] [--no-render]

步骤：① 解析截图（shots/ 里有就用新的，没有用占位，裁好放 build/_cache/shots/）→ ② 重渲染全部示意图
（diagrams/pNN_*.html → 同名 .png，无头 Chrome）→ ③ 按 spec.md 生成 ../WickMind-决赛答辩PPT-v4.pptx →
④ LibreOffice 渲染逐页 PNG + 拼图到 build/_render/（v4_montage.png）→ ⑤ 打印页面上残留的 {{占位}}、匿名自查命中、讲稿字数。

页面文字（标题 / 主句 / 要点 / 讲者备注）从 ../spec.md 解析，与 spec 一字不差；只有图中小标签写在本文件里。
"""
from __future__ import annotations

import re
import sys
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from deck import *  # noqa: E402,F403
from deck import _shadow  # noqa: E402
import shots as SH  # noqa: E402

HERE = Path(__file__).parent
DIAG = V4 / "diagrams"
OUT = V4 / "WickMind-决赛答辩PPT-v4.pptx"
RENDER_DIR = HERE / "_render"
MAIN_SIZE = 22
BUL_SIZE = 19
N_PAGES = 13


# ---------------------------------------------------------------- spec
def parse_spec() -> dict[int, dict]:
    src = (V4 / "spec.md").read_text(encoding="utf-8").split("## 讲稿全文")[0]
    pages: dict[int, dict] = {}
    for m in re.finditer(r"^## 第 (\d+) 页 · .*?$(.*?)(?=^## |\Z)", src, re.S | re.M):
        n, body = int(m.group(1)), m.group(2)
        title = re.search(r"- \*\*标题\*\*：(.+)", body).group(1).strip()
        main = re.search(r"- \*\*主句\*\*：(.+)", body).group(1).strip()
        bl = re.search(r"- \*\*要点\*\*：(.*?)\n(?=- \*\*)", body, re.S).group(1)
        items = [x.strip() for x in re.findall(r"^\s+- (.+)$", bl, re.M)]
        note = re.search(r"- \*\*讲者备注\*\*（[^）]*）：(.+)", body).group(1).strip()
        pages[n] = {"title": title, "main": main, "bullets": items, "notes": note}
    assert len(pages) == N_PAGES, f"spec 解析到 {len(pages)} 页"
    return pages


def count_chars(s: str) -> int:
    """讲稿字数口径：汉字与全角字符各 1，连续英文 / 数字串 1，标点与空格不计。"""
    n = len(re.findall(r"[一-鿿]", s))
    n += len(re.findall(r"[A-Za-z0-9][A-Za-z0-9.\-]*", s))
    return n


P = parse_spec()
SHOT: dict[str, tuple[Path, bool]] = {}


# ---------------------------------------------------------------- 小工具
def lead(s, x, y, w, t: str, size: float = MAIN_SIZE, color="ink") -> float:
    """主句：放不下一行时只在 ，；： 之后断行。返回底部 y。"""
    if measure(t, size, w)[0] > 1:
        chunks = [c for c in re.split(r"(?<=[，；：、])", t) if c]
        lines = [""]
        for c in chunks:
            if lines[-1] and measure(lines[-1] + c, size, w)[0] > 1:
                lines.append(c)
            else:
                lines[-1] += c
        t = "\n".join(lines)
    _, h = measure(t, size, w, line_spacing=1.12)
    text(s, x, y, w, h + 0.05, t, size=size, color=color, line_spacing=1.12)
    return y + h + 0.05


def left_column(s, box: Box, w: float, pg: dict, top: float = 0.2, numbered: bool = False,
                colors=("sky", "grass", "sun_d")) -> float:
    y = lead(s, box.x, box.y + top, w, pg["main"])
    if pg["bullets"]:
        y = bullets(s, box.x, y + 0.42, w, pg["bullets"], size=BUL_SIZE, gap=0.3, numbered=numbered, colors=colors)
    return y


def top_main(s, box: Box, pg: dict) -> float:
    return lead(s, box.x, box.y, box.w, pg["main"])


def diagram(s, name: str, x, y, w, h, align="center", valign="middle") -> Box:
    png = DIAG / name
    if not png.exists():
        card(s, x, y, w, h, fill=None, line="ink2")
        text(s, x, y + h / 2 - 0.2, w, 0.4, f"示意图待插入：{name}", size=16, color="ink2", align="center")
        print(f"[v4] 占位：diagrams/{name} 还没有")
        return Box(x, y, w, h)
    return image(s, png, x, y, w=w, h=h, frame=False, align=align, valign=valign, dpi=260)


def shot(s, name: str, x, y, w=None, h=None, fit="contain", **kw) -> Box:
    path, placeholder = SHOT[name]
    return image(s, path, x, y, w=w, h=h, fit=fit, **kw)


def stage_tag(s, x, y, t: str, fill: str, color="white"):
    return pill(s, x, y, t, color=color, fill=fill, size=16, line="white", line_w=2.0)


# ---------------------------------------------------------------- 页面
def build() -> Path:
    d = Deck()

    def page(n, accent):
        s, box = d.page(P[n]["title"], no=n, accent=accent)
        notes(s, P[n]["notes"])
        return s, box

    # 1 封面 ----------------------------------------------------------
    s = d.new()
    d.full_bg(s, ASSETS / "cover_bg.png")
    d.logo(s, 0.25, 0.29, 2.42)
    x = 1.19
    text(s, x, 3.95, 7.2, 0.85, P[1]["title"], size=44, bold=True, color="blue")
    tw = text_width(P[1]["title"], 44, bold=True)
    mascot(s, x + tw + 0.2, 3.9, 0.86, "cheer")
    text(s, x, 4.92, 7.2, 0.5, P[1]["main"], size=24, bold=True, color="navy")
    tag = P[1]["bullets"][0].split(" · ", 1)
    text(s, x, 5.62, 7.0, 0.8, tag[0] + "\n" + tag[1], size=18, color="navy", line_spacing=1.1)
    notes(s, P[1]["notes"])

    # 2 真问题 --------------------------------------------------------
    s, box = page(2, "coral")
    lw = 4.15
    left_column(s, box, lw, P[2], top=0.3, colors=("coral", "sky", "sun_d"))
    diagram(s, "p02_problem.png", box.x + lw + 0.4, box.y + 0.05, box.w - lw - 0.4, box.h - 0.05)

    # 3 作品一览 ------------------------------------------------------
    s, box = page(3, "sky")
    y = top_main(s, box, P[3])
    diagram(s, "p03_flow.png", box.x, y + 0.2, box.w, box.b - y - 0.2, valign="top")

    # 4 学段自适应 ----------------------------------------------------
    s, box = page(4, "grass")
    lw = 3.95
    left_column(s, box, lw, P[4], top=0.3, colors=("grass", "berry"))
    rx = box.x + lw + 0.45
    rw = box.r - rx
    gap = 0.3
    sw = (rw - gap) / 2
    sh_h = (sw - 0.14) * 9 / 16 + 0.14
    a = shot(s, "03-场景课-小学.png", rx, box.y + 0.05, w=sw, h=sh_h, fit="cover")
    b = shot(s, "04-场景课-高中.png", rx + sw + gap, box.y + 0.05, w=sw, h=sh_h, fit="cover")
    stage_tag(s, a.x + 0.12, a.b - 0.2, "小学 · 童趣画风", "coral")
    stage_tag(s, b.x + 0.12, b.b - 0.2, "高中 · 沉稳画风", "berry")
    diagram(s, "p04_profiles.png", rx, a.b + 0.42, rw, box.b - a.b - 0.42, valign="top")

    # 5 场景课 --------------------------------------------------------
    s, box = page(5, "sun")
    lw = 3.55
    cols = ("coral", "sky", "grass")
    left_column(s, box, lw, P[5], top=0.3, numbered=True, colors=cols)
    sx = box.x + lw + 0.45
    sw = box.r - sx
    sb = shot(s, "03-场景课-小学.png", sx, box.y + 0.02, w=sw, h=(sw - 0.14) * 9 / 16 + 0.14, fit="cover")

    def at(fx, fy):
        return sb.x + 0.07 + fx * (sb.w - 0.14), sb.y + 0.07 + fy * (sb.h - 0.14)

    # 坐标按 shots/03-场景课-小学.png（五年级第 19 课）：告示牌右上角、黑板左上角、"听故事"气泡右上；字幕气泡左上；星星计数左侧
    for (fx, fy), lab, col in [((0.215, 0.145), "1", cols[0]), ((0.795, 0.44), "1", cols[0]),
                               ((0.345, 0.115), "1", cols[0]), ((0.10, 0.70), "2", cols[1]),
                               ((0.86, 0.05), "3", cols[2])]:
        badge(s, *at(fx, fy), lab, fill=col, d=0.5, size=20)

    # 6 模态（上）-----------------------------------------------------
    s, box = page(6, "berry")
    y = top_main(s, box, P[6]) + 0.25
    labels = [("讲一讲", "sky"), ("看动画", "grass"), ("听故事", "coral")]
    names = ["07-讲一讲.png", "08-看动画.png", "09-听故事.png"]
    for c, (lab, col), nm, cap in zip(box.cols(3, gap=0.32), labels, names, P[6]["bullets"]):
        pill(s, c.x, y, lab, color="white", fill=col, size=18, line="white", depth=f"{col}_d")
        bx = shot(s, nm, c.x, y + 0.5, w=c.w, h=c.w / 1.34, fit="cover")
        head, rest = cap.split("：", 1)
        text(s, c.x, bx.b + 0.2, c.w, 0.9, f"**{head}：**{rest}", size=BUL_SIZE, line_spacing=1.05)

    # 7 模态（下）-----------------------------------------------------
    s, box = page(7, "coral")
    y = top_main(s, box, P[7]) + 0.16
    pill(s, box.x, y, "玩一玩 · 共 7 种模板 · 114 个小游戏", color="ink", fill="sun", size=18, depth="sun_d")
    y += 0.56
    games = [("20-游戏-排序交换.png", "小学 · 排序交换", "coral_d"), ("21-游戏-像素涂格.png", "小学低年级 · 像素涂格", "sun_d"),
             ("22-游戏-找划分.png", "高中 · 找划分条件", "berry_d")]
    gh = 1.92
    for c, (nm, lab, col) in zip(Box(box.x, y, box.w, gh).cols(3, gap=0.32), games):
        t = shot(s, nm, c.x, c.y, w=c.w, h=gh, fit="cover", focus=(0.5, 0.2))
        text(s, c.x, t.b + 0.1, c.w, 0.32, lab, size=16, bold=True, color=f"{col}" if col != "sun_d" else "sun_d",
             align="center")
    y = t.b + 0.56
    caps = P[7]["bullets"]
    ch = box.b - y - 0.58
    for c, nm, cap in zip(box.cols(3, gap=0.32), ["10-考考你.png", "11-编程判题.png", "12-讲义课件.png"], caps):
        bx = shot(s, nm, c.x, y, w=c.w, h=ch, fit="cover", focus=(0.5, 0.0))
        head, rest = cap.split("：", 1)
        text(s, c.x, bx.b + 0.08, c.w, 0.62, f"**{head}：**{rest}", size=16, line_spacing=1.0)

    # 8 问小灯 --------------------------------------------------------
    s, box = page(8, "sky")
    lw = 3.85
    left_column(s, box, lw, P[8], top=0.3, colors=("grass", "coral", "sky"))
    dx = box.r - 3.75
    db = diagram(s, "p08_call.png", dx, box.y + 0.1, 3.75, box.h - 0.1, valign="top")
    mx = box.x + lw + 0.4
    shot(s, "13-实时通话.png", mx, box.y + 0.05, w=dx - mx - 0.35, h=box.h - 0.15, fit="contain", valign="top")

    # 9 架构 ----------------------------------------------------------
    s, box = page(9, "grass")
    y = top_main(s, box, P[9]) + 0.18
    cs = Box(box.x, y, box.w, 0.4).cols(3, gap=0.35)
    bots = [bullets(s, c.x, c.y, c.w, [b], size=BUL_SIZE, colors=(col,)) for c, b, col in
            zip(cs, P[9]["bullets"], ("ink", "sun_d", "coral"))]
    y = max(bots) + 0.25
    diagram(s, "p09_arch.png", box.x, y, box.w, box.b - y - 0.08, valign="top")

    # 10 调用策略 -----------------------------------------------------
    s, box = page(10, "sun")
    y = top_main(s, box, P[10]) + 0.2
    diagram(s, "p10_pipeline.png", box.x, y, box.w, box.b - y + 0.05, valign="top")

    # 11 个性化 -------------------------------------------------------
    s, box = page(11, "berry")
    lw = 4.0
    left_column(s, box, lw, P[11], top=0.3, colors=("sky", "sun_d", "berry"))
    diagram(s, "p11_path.png", box.x + lw + 0.4, box.y + 0.05, box.w - lw - 0.4, box.h - 0.05, align="right")

    # 12 难题与创新 ---------------------------------------------------
    s, box = page(12, "coral")
    y = top_main(s, box, P[12]) + 0.22
    lw = 7.0
    pill(s, box.x, y, "四个难题 → 我们的解法", color="white", fill="coral", size=17, depth="coral_d")
    rx = box.x + lw + 0.4
    rw = box.r - rx
    pill(s, rx, y, "三个创新点", color="ink", fill="sun", size=17, depth="sun_d")
    y += 0.58
    probs = [("配音模型偶尔改词", "转写比对，不合格就重做"),
             ("插画里物件位置不可控", "构图模板 + 看图校验热区"),
             ("题目答案可能出错", "双模型核对 + 服务端重算"),
             ("现场等模型太慢", "预生成入库 + 演示直出")]
    rh, rg = 0.86, 0.15
    for i, (p_, a_) in enumerate(probs):
        ry = y + i * (rh + rg)
        card(s, box.x, ry, lw, rh, radius=0.16, depth=0.06)
        text(s, box.x + 0.25, ry, 2.75, rh, p_, size=18, color="ink2", anchor="middle")
        text(s, box.x + 3.05, ry, 0.45, rh, "→", size=24, bold=True, color="coral_d", anchor="middle", align="center")
        text(s, box.x + 3.55, ry, lw - 3.7, rh, f"**{a_}**", size=19, anchor="middle")
    inno = [("sun", "教育模式", "一节课 = 一关游戏", "场景 + 闯关地图 + 星星贴纸"),
            ("sky", "交互设计", "会说话、带出处的小灯", "实时语音，回答标明教材页码"),
            ("grass", "技术路线", "生成 + 机器审核", "内容流水线，现场零等待")]
    ih = (4 * rh + 3 * rg - 2 * 0.18) / 3
    for i, (col, k, t1, t2) in enumerate(inno):
        iy = y + i * (ih + 0.18)
        card(s, rx, iy, rw, ih, fill=f"{col}_soft", line=None, depth=0.06, depth_color=f"{col}", radius=0.18)
        badge(s, rx + 0.42, iy + ih / 2, str(i + 1), fill=col if col != "sun" else "sun_d", d=0.5, size=20)
        text(s, rx + 0.85, iy + 0.12, rw - 1.0, 0.36, f"{k}", size=16, color="ink2", bold=True, warn=False)
        text(s, rx + 0.85, iy + 0.44, rw - 1.0, 0.4, t1, size=20, bold=True)
        text(s, rx + 0.85, iy + 0.86, rw - 1.0, 0.36, t2, size=18, color="ink2")

    # 13 结尾 ---------------------------------------------------------
    s = d.new()
    d.full_bg(s, ASSETS / "cover_bg.png")
    d.logo(s, 0.25, 0.29, 2.42)
    text(s, x, 3.95, 7.4, 0.8, P[13]["title"], size=40, bold=True, color="blue")
    text(s, x, 4.85, 7.4, 0.5, P[13]["main"], size=22, bold=True, color="navy")
    nums = [t.strip() for t in P[13]["bullets"][0].split("·")]
    px, py = x, 5.5
    for t in nums:
        w = text_width(t, 18, bold=True) + 0.32
        if px + w > x + 6.5:
            px, py = x, py + 0.56
        pill(s, px, py, t, color="navy", fill="white", line=None, size=18, h=0.44)
        px += w + 0.14
    for i, st in enumerate(("cheer", "speaking", "listening", "idle")):
        mascot(s, x + i * 0.85, py + 0.6, 0.62, st)
    notes(s, P[13]["notes"])

    cp = d.prs.core_properties
    cp.author = ""
    cp.last_modified_by = ""
    cp.title = "WickMind · 小灯"
    cp.subject = cp.keywords = cp.comments = cp.category = ""
    return d.save(OUT)


# ---------------------------------------------------------------- 检查
def check(pptx: Path) -> None:
    z = zipfile.ZipFile(pptx)
    xml = {n: z.read(n).decode("utf-8", "ignore") for n in z.namelist() if n.endswith(".xml")}
    slides = {n: v for n, v in xml.items() if re.match(r"ppt/slides/slide\d+\.xml", n)}
    left = sorted({m for v in slides.values() for m in re.findall(r"\{\{[^}]+\}\}", re.sub(r"<[^>]+>", "", v))})
    print(f"[v4] 页面上残留占位 {len(left)} 个：{'、'.join(left) if left else '无'}")
    bad = re.compile(r"学院|学校|湖州|杭州|队伍名|队名|学号|指导教师|指导老师|Kandao|kandao|@\w")
    hits = [(n, m.group(0)) for n, v in xml.items() for m in bad.finditer(re.sub(r"<[^>]+>", " ", v))]
    print(f"[v4] 匿名自查命中 {len(hits)} 处" + ("：" + "；".join(f"{n}:{h}" for n, h in hits[:10]) if hits else ""))
    total = sum(count_chars(P[n]["notes"]) for n in P)
    per = "  ".join(f"{n}:{count_chars(P[n]['notes'])}" for n in P)
    print(f"[v4] 讲稿 {total} 字（{per}）≈ {total / 200:.1f} 分钟（200 字/分）")
    print(f"[v4] 文件大小 {pptx.stat().st_size / 1e6:.1f} MB")


def write_script() -> Path:
    """从 spec 生成 讲稿.md（讲稿全文 + 每页时长 + 追问要点），与 pptx 备注一字不差。"""
    src = (V4 / "spec.md").read_text(encoding="utf-8")
    qa = src.split("## 可能的追问与回答要点（不上页面、不计时）")[1].split("\n## ")[0].strip()
    total = sum(count_chars(P[n]["notes"]) for n in P)
    lines = ["# WickMind 决赛答辩讲稿（第 4 版）", "",
             f"> 由 `build/build_v4.py` 从 `spec.md` 自动生成，改讲稿请改 spec 再重建。共 {total} 字"
             f"（汉字 + 英文 / 数字串，标点不计），按 200 字 / 分钟约 {total / 200:.1f} 分钟；限时 7 分钟。", ""]
    acc = 0.0
    for n in P:
        c = count_chars(P[n]["notes"])
        acc += c / 200 * 60
        lines += [f"## {n:02d} {P[n]['title']}（{c} 字，约 {c / 200 * 60:.0f} s，累计 {acc // 60:.0f}:{acc % 60:02.0f}）", "",
                  P[n]["notes"], ""]
    lines += ["---", "", "## 可能的追问与回答要点（问答 7 分钟）", "", qa, ""]
    out = V4 / "讲稿.md"
    out.write_text("\n".join(lines), encoding="utf-8")
    return out


def render_diagrams() -> None:
    from svg2png import Browser
    with Browser() as b:
        for h in sorted(DIAG.glob("p*.html")):
            b.shot(h, h.with_suffix(".png"), dpr=2, transparent=True, width=1600, height=900)
    print(f"[v4] 示意图已重渲染：{', '.join(p.stem for p in sorted(DIAG.glob('p*.html')))}")


def render_all(pptx: Path) -> Path:
    from render import montage, to_pdf, to_pngs
    RENDER_DIR.mkdir(parents=True, exist_ok=True)
    pdf = to_pdf(pptx, RENDER_DIR)
    pngs = to_pngs(pdf, RENDER_DIR, 110)
    return montage(pngs, RENDER_DIR / "v4_montage.png", cols=3)


if __name__ == "__main__":
    SHOT.update(SH.resolve())
    if "--no-diagrams" not in sys.argv:
        render_diagrams()
    out = build()
    check(out)
    print("[v4] 讲稿", write_script())
    if "--no-render" not in sys.argv:
        print("MONTAGE", render_all(out))
