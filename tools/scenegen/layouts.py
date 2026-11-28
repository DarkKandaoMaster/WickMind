"""固定构图模板：每种构图的物件热区坐标固定（插画百分比），插画提示词按构图写死物件的位置。

- 物件 obj1 / obj2：画面里"能写字"的东西（告示牌 / 黑板 / 海报 / 屏幕 / 玻璃板），前端把入口文字写在上面；
  box = 写字面的 {x, y, w, h}（左上角 + 宽高，百分比），skin = 前端文字样式。
- 气泡候选点 bubbles：按优先级排；看图校验时挑出"附近是空的"点，依次分给 bubble 入口。
- 禁区（loader 校验）：入口 y 在 18～88；左下角 x < 30 且 y > 65 留给小灯。
"""

from __future__ import annotations

KID_STYLE = (
    "Warm, playful children's educational game art, flat vector illustration with soft gradients and gentle shading, "
    "rounded friendly shapes, bright but harmonious palette (sunny yellow, sky blue, grass green, coral, cream), "
    "clean outlines, high detail, no text, no letters, no numbers, no watermark. "
)
TEEN_STYLE = (
    "Polished, mature flat vector illustration for a teen science-learning app, sophisticated muted palette "
    "(deep teal, slate blue, warm amber accents, off-white), soft volumetric light, clean geometric shapes, "
    "high detail, no text, no letters, no numbers, no watermark. "
)
STYLE_PREFIX = {"kid": KID_STYLE, "teen": TEEN_STYLE}

COMMON_TAIL = (
    " Wide 3:2 landscape game scene. All boards, signs, posters and screens are completely blank (no writing, no symbols). "
    "Keep the bottom-left corner (left 28% of the width, bottom 35% of the height) uncluttered and low-detail "
    "(ground / floor only) for a mascot character. Keep the very top 10% and bottom 10% free of important details."
)

LAYOUTS: dict[str, dict] = {
    # ---------------- kid ----------------
    "k-sign-board": {
        "style": "kid",
        "setting": "室外（操场、公园、小镇、农场、码头……）：左边木头告示牌，右边画架上的绿色黑板，上方三分之一是天空",
        "objects": {
            "obj1": {"what": "左边的木头告示牌", "skin": "wood", "box": [1.2, 22.5, 21.4, 22.5],
                      "prompt": "On the far left edge, a big blank wooden signboard on a sturdy post; its board fills roughly "
                                "x 1–23% and y 22–45% of the frame."},
            "obj2": {"what": "右边画架上的绿色黑板", "skin": "chalk", "box": [82.4, 35.5, 15.4, 21.0],
                      "prompt": "On the far right edge, a blank green chalkboard standing on a wooden easel; the chalkboard "
                                "surface fills roughly x 82–98% and y 35–57% of the frame."},
        },
        "bubbles": [[31, 24], [47, 23], [64, 21], [80, 22], [56, 33], [38, 34], [72, 30]],
        "prompt": "Open blue sky with a few small clouds across the upper third (keep x 25–80%, y 12–35% mostly empty sky). "
                  "The main subject of the scene sits in the middle (x 28–78%, y 45–85%).",
    },
    "k-poster-screen": {
        "style": "kid",
        "setting": "室内（教室、图书馆、邮局、超市、科技馆……）：左边墙上一张大海报纸，右边墙上一块大电视屏幕，上半部分是比较空的墙面",
        "objects": {
            "obj1": {"what": "左边墙上的大白纸海报", "skin": "paper", "box": [3.0, 22.0, 20.0, 28.0],
                      "prompt": "On the left wall, a large blank cream-colored paper poster pinned with colorful pins; the "
                                "poster fills roughly x 3–23% and y 22–50% of the frame."},
            "obj2": {"what": "右边墙上的大电视屏幕", "skin": "screen", "box": [74.0, 22.0, 23.0, 22.0],
                      "prompt": "On the right wall, a big wall-mounted flat TV screen that is switched on but completely blank "
                                "(soft glowing light blue); the screen fills roughly x 74–97% and y 22–44% of the frame."},
        },
        "bubbles": [[34, 23], [50, 21], [64, 24], [42, 33], [58, 33], [86, 58], [72, 52]],
        "prompt": "The upper middle of the wall (x 28–70%, y 12–36%) is plain and empty (soft wallpaper, maybe a window "
                  "far away). The main subject sits in the middle (x 28–75%, y 42–85%).",
    },
    "k-sign-right": {
        "style": "kid",
        "setting": "室外（森林、海边、花园、山坡……）：右边木头告示牌，左边一块挂在树上或立着的小黑板，上方是天空",
        "objects": {
            "obj1": {"what": "右边的木头告示牌", "skin": "wood", "box": [76.0, 22.5, 21.5, 22.5],
                      "prompt": "On the far right edge, a big blank wooden signboard on a sturdy post; its board fills roughly "
                                "x 76–98% and y 22–45% of the frame."},
            "obj2": {"what": "左边立着的绿色小黑板", "skin": "chalk", "box": [3.0, 30.0, 16.0, 20.0],
                      "prompt": "On the left side, a blank green chalkboard standing on a small wooden stand; the chalkboard "
                                "surface fills roughly x 3–19% and y 30–50% of the frame (the ground below it stays empty)."},
        },
        "bubbles": [[30, 22], [46, 21], [62, 23], [38, 33], [54, 32], [68, 34], [88, 60]],
        "prompt": "Open sky across the upper third (keep x 25–72%, y 12–35% mostly empty sky). "
                  "The main subject of the scene sits in the middle (x 28–74%, y 45–85%).",
    },
    # ---------------- teen ----------------
    "t-glass-tablet": {
        "style": "teen",
        "setting": "现代实验室 / 研究站 / 工作室：左边磨砂玻璃展示板，右下方工作台上一台平板，背景大窗",
        "objects": {
            "obj1": {"what": "左边的磨砂玻璃展示板", "skin": "glass", "box": [5.0, 30.5, 23.0, 27.0],
                      "prompt": "On the left, a large blank frosted-glass display board on a slim stand; the glass panel fills "
                                "roughly x 5–28% and y 30–57% of the frame."},
            "obj2": {"what": "右边工作台上的平板电脑", "skin": "screen", "box": [72.0, 52.0, 17.0, 14.0],
                      "prompt": "On the right, a workbench with a large blank tablet propped up facing the viewer; the tablet "
                                "screen fills roughly x 72–89% and y 52–66% of the frame."},
        },
        "bubbles": [[36, 22], [55, 22], [76, 24], [88, 40], [45, 34], [64, 34], [90, 76]],
        "prompt": "Large windows or a calm background wall in the upper part (x 30–95%, y 12–38% fairly uncluttered). "
                  "The main subject stands in the middle (x 30–70%, y 35–85%).",
    },
    "t-board-monitor": {
        "style": "teen",
        "setting": "教室 / 自习室 / 创客空间 / 控制室：左边墙上一块深色大黑板，右边桌上一台大显示器",
        "objects": {
            "obj1": {"what": "左边墙上的深色大黑板", "skin": "chalk", "box": [4.0, 24.0, 25.0, 26.0],
                      "prompt": "On the left wall, a large blank dark slate-green chalkboard; the board fills roughly "
                                "x 4–29% and y 24–50% of the frame."},
            "obj2": {"what": "右边桌上的大显示器", "skin": "screen", "box": [72.0, 32.0, 22.0, 19.0],
                      "prompt": "On the right, a desk with a large blank computer monitor facing the viewer, screen softly lit "
                                "and empty; the screen fills roughly x 72–94% and y 32–51% of the frame."},
        },
        "bubbles": [[40, 22], [57, 21], [74, 22], [48, 34], [62, 36], [86, 62], [52, 60]],
        "prompt": "The upper middle wall (x 32–70%, y 12–36%) is calm and uncluttered. "
                  "The main subject sits in the middle (x 32–70%, y 40–85%).",
    },
}


# 气泡候选点追加（下标 7 起，旧图的看图校验结果按下标对应，前 7 个不能改顺序 / 坐标）
_EXTRA_BUBBLES = {
    "k-sign-board": [[39, 25], [55, 24], [72, 24]],
    "k-poster-screen": [[42, 24], [57, 23], [50, 34]],
    "k-sign-right": [[38, 24], [54, 23], [46, 34]],
    "t-glass-tablet": [[46, 23], [66, 23], [84, 26]],
    "t-board-monitor": [[48, 23], [65, 23], [40, 33]],
}
for _lid, _pts in _EXTRA_BUBBLES.items():
    LAYOUTS[_lid]["bubbles"] = LAYOUTS[_lid]["bubbles"] + _pts


def layouts_for(style: str) -> dict[str, dict]:
    return {k: v for k, v in LAYOUTS.items() if v["style"] == style}


def describe_for_planner(style: str) -> str:
    lines = []
    for lid, lay in layouts_for(style).items():
        objs = "；".join(f"{sid} = {o['what']}（文字样式 {o['skin']}）" for sid, o in lay["objects"].items())
        lines.append(f"- `{lid}`：{lay['setting']}。物件：{objs}；另有 4 个漂浮气泡位 b1～b4（天空 / 墙面上方）。")
    return "\n".join(lines)


def scene_prompt(layout_id: str, subject: str) -> str:
    lay = LAYOUTS[layout_id]
    objs = " ".join(o["prompt"] for o in lay["objects"].values())
    return STYLE_PREFIX[lay["style"]] + "Wide game scene: " + subject.strip().rstrip(".") + ". " + objs + " " + lay["prompt"] + COMMON_TAIL


MAP_PROMPT = (
    "Wide landscape game level-select map seen from a gentle three-quarter top-down view: a winding path starting near the "
    "bottom-left area and curving across the scene to a landmark at the top-right. Along the path there are exactly {n} large "
    "round flat empty platforms, evenly spaced, clearly visible, nothing on them. {theme} "
    "Leave the top-left sky area fairly open. Keep the very top 10% and bottom 8% free of platforms."
)


# ================================================================ 入口间距（按前端实际尺寸算）
# 尺寸取自 frontend/src/app/game.css（改了前端要同步这里）：
# - 场景插画 .g-stage：宽 = max(100vw, 100dvh × 1.5)，3:2，cover 居中（16:9 屏上下各裁掉约 7.8%）；入口坐标是插画百分比。
# - kid 气泡 .g-bubble：直径 clamp(104px, 9.2vw, 140px)，translate(-50%,-50%) 居中，g-float 上下漂 12px（各气泡相位错开）。
#   1366×768 下 ≈ 126px = 插画宽的 9.2%、高的 13.8%；1920×1080 下 140px = 7.3% / 10.9%。
# - teen 药丸 .g-gpill：padding 10/18、图标 40、间距 12，标题 16px、小字 12px 不换行 → 宽 ≈ 80 + max(标题, 小字) px，高 ≈ 60px（定宽，不随屏宽）。
# - 物件 .g-obj：文字居中，标题 / 小字字号按 skin（wood / chalk / glass / paper / screen）各有 clamp，宽度上限 92%。
# - 宝箱（全部核心活动完成后出现）：kid 气泡在 (89.5%, 70%)，teen 药丸在 (86%, 72%)。
# - 小灯在视口左下角（left 28、bottom 22、身体 176px，矮屏 140px）；顶栏约 84px 高（矮屏 ≤820 约 70px）。
# 规则：在下面几种常见横屏尺寸下逐一换算成插画上的像素，任意两个入口（含宝箱）之间留 GAP 像素（竖直方向再扣掉漂浮 12px），
# 气泡不压物件文字、不压小灯，气泡上沿钻到顶栏下面不超过 HUD_OVERLAP 像素。
import math

SCREENS = [(1366, 768), (1920, 1080), (1280, 720), (1440, 900), (1536, 864), (1280, 800), (1024, 768)]
ASPECT = 1.5
GAP = 16
FLOAT = 12
HUD_OVERLAP = 10
Y_MIN, Y_MAX = 18.0, 88.0
CHEST = {"kid": {"x": 89.5, "y": 70.0, "label": "领星星", "sub": "本课小结"},
         "teen": {"x": 86.0, "y": 72.0, "label": "领星星", "sub": "本课小结"}}
# skin → (标题 clamp(min, vw, max), 字间距, 小字 clamp, 标题与小字间距)
SKIN_FONT = {
    "wood": ((26, 3.1, 48), 4, (13, 1.25, 19), 4),
    "chalk": ((24, 2.6, 40), 3, (12, 1.1, 17), 4),
    "glass": ((20, 1.9, 30), 1, (12, 1.0, 15), 6),
    "paper": ((20, 2.0, 32), 2, (12, 1.0, 16), 4),
    "screen": ((18, 1.8, 28), 1, (11, 0.95, 14), 4),
}


def _cl(spec, vw):
    lo, v, hi = spec
    return max(lo, min(v / 100 * vw, hi))


def _tw(s: str, fs: float, ls: float = 0) -> float:
    return sum((1.0 if ord(c) > 255 else 0.6) * fs + ls for c in s or "")


def _stage(W, H):
    sw = max(W, H * ASPECT)
    sh = sw / ASPECT
    return sw, sh, (sw - W) / 2, (sh - H) / 2


def _shape(e: dict, style: str, W: int, H: int):
    """入口在某屏幕下占的形状（插画像素坐标）：("c", cx, cy, r) 或 ("r", x0, y0, x1, y1)。物件给的是文字区。"""
    sw, sh, _, _ = _stage(W, H)
    if e.get("type") == "objbox":          # 物件整个热区（点按范围）
        return ("r", e["x"] / 100 * sw, e["y"] / 100 * sh, (e["x"] + e["w"]) / 100 * sw, (e["y"] + e["h"]) / 100 * sh)
    if e.get("type") == "object":
        bx, by, bw, bh = e["x"] / 100 * sw, e["y"] / 100 * sh, e["w"] / 100 * sw, e["h"] / 100 * sh
        lf_s, ls, sf_s, mt = SKIN_FONT.get(e.get("skin") or "wood", SKIN_FONT["wood"])
        lf, sf = _cl(lf_s, W), _cl(sf_s, W)
        maxw = bw * 0.92
        lw, sw_ = _tw(e.get("label", ""), lf, ls), _tw(e.get("sub", ""), sf)
        ll, sl = max(1, math.ceil(lw / maxw)), (math.ceil(sw_ / maxw) if e.get("sub") else 0)
        tw = min(max(lw, sw_), maxw)
        th = lf * 1.2 * ll + (mt + sf * 1.2 * sl if sl else 0)
        cx, cy = bx + bw / 2, by + bh / 2
        return ("r", cx - tw / 2, cy - th / 2, cx + tw / 2, cy + th / 2)
    cx, cy = e["x"] / 100 * sw, e["y"] / 100 * sh
    if style == "kid":
        d = max(104, min(0.092 * W, 140))
        return ("c", cx, cy, d / 2)
    w = 80 + max(_tw(e.get("label", ""), 16), _tw(e.get("sub", ""), 12))
    return ("r", cx - w / 2, cy - 30, cx + w / 2, cy + 30)


def _gap(a, b, floating: bool) -> float:
    """两个形状之间的距离（像素；重叠为负）。floating：竖直方向扣掉漂浮幅度。"""
    fl = FLOAT if floating else 0
    if a[0] == "c" and b[0] == "c":
        dx, dy = a[1] - b[1], max(0.0, abs(a[2] - b[2]) - fl)
        return math.hypot(dx, dy) - a[3] - b[3]
    if a[0] == "r" and b[0] == "r":
        dx = max(a[1] - b[3], b[1] - a[3], 0.0)
        dy = max(a[2] - b[4], b[2] - a[4], 0.0)
        if dx == 0 and dy == 0:
            return -1.0
        dy = max(0.0, dy - fl) if dx == 0 else dy
        return max(dx, dy) if (dx == 0 or dy == 0) else math.hypot(dx, dy)
    c, r = (a, b) if a[0] == "c" else (b, a)
    dx = max(r[1] - c[1], 0.0, c[1] - r[3])
    dy = max(r[2] - c[2], 0.0, c[2] - r[4])
    dy = max(0.0, dy - fl)
    return math.hypot(dx, dy) - c[3]


def _lamp_rect(W, H):
    sw, sh, cx, cy = _stage(W, H)
    body = 140 if H <= 820 else 176
    return ("r", cx + 28, cy + H - 22 - body, cx + 28 + body, cy + H - 22)


def min_center_y(e: dict, style: str) -> float:
    """气泡中心 y 的下限（%）：上沿钻到顶栏下面不超过 HUD_OVERLAP 像素，且不小于 Y_MIN。"""
    lo = Y_MIN
    for W, H in SCREENS:
        sw, sh, _, cy = _stage(W, H)
        hud = 70 if H <= 820 else 84
        s = _shape({**e, "x": 50, "y": 50}, style, W, H)
        half = s[3] if s[0] == "c" else (s[4] - s[2]) / 2
        lo = max(lo, (cy + hud - HUD_OVERLAP + half) / sh * 100)
    return round(lo + 0.05, 1)


def _conflict(e1: dict, e2: dict, style: str) -> str | None:
    for W, H in SCREENS:
        g = _gap(_shape(e1, style, W, H), _shape(e2, style, W, H), floating=True)
        types = {e1.get("type"), e2.get("type")}
        need = 0.0 if "objbox" in types else GAP / 2 if "object" in types else GAP
        if g < need:
            return f"{W}×{H} 下间距 {g:.0f}px（要 ≥{need:.0f}）"
    return None


def _obstacles(objects: list[dict], style: str) -> list[tuple[str, dict]]:
    chest = {"type": "bubble", **CHEST[style]}
    out = []
    for o in objects:
        out.append((f"物件「{o.get('label', '')}」的文字", o))
        out.append((f"物件「{o.get('label', '')}」的热区", {**o, "type": "objbox"}))
    return out + [("宝箱", chest)]


def bubble_problems(e: dict, others: list[tuple[str, dict]], style: str) -> list[str]:
    """一个气泡和其它入口 / 宝箱 / 小灯 / 顶栏的冲突（空列表 = 合格）。others = [(名字, 入口)]。"""
    out = []
    if not Y_MIN <= e["y"] <= Y_MAX:
        out.append(f"y {e['y']} 不在 {Y_MIN:g}～{Y_MAX:g}")
    if e["x"] < 30 and e["y"] > 65:
        out.append("中心落在左下角小灯区")
    ymin = min_center_y(e, style)
    if e["y"] < ymin - 0.05:
        out.append(f"太靠上，会钻到顶栏下面（y 要 ≥ {ymin}）")
    for name, o in others:
        why = _conflict(e, o, style)
        if why:
            out.append(f"和{name}太近：{why}")
    for W, H in SCREENS:
        if _gap(_shape(e, style, W, H), _lamp_rect(W, H), floating=True) < GAP / 2:
            out.append(f"{W}×{H} 下压到小灯")
            break
    return out


def scene_entry_problems(entries: list[dict], style: str) -> list[str]:
    """整个场景的入口间距检查（entries = [{type, x, y, w?, h?, skin?, label, sub}]），手写 yaml 也能用。"""
    objs = [e for e in entries if e.get("type") == "object"]
    bubs = [e for e in entries if e.get("type") != "object"]
    out = []
    for i, b in enumerate(bubs):
        others = _obstacles(objs, style) + [(f"气泡「{o.get('label', '')}」", o) for o in bubs[i + 1:]]
        for p in bubble_problems(b, others, style):
            out.append(f"气泡「{b.get('label', '')}」({b['x']:g}, {b['y']:g})：{p}")
    for i, a in enumerate(objs):
        for o in objs[i + 1:]:
            why = _conflict(a, o, style)
            if why:
                out.append(f"物件「{a.get('label')}」和「{o.get('label')}」的文字太近：{why}")
    return out


def pick_bubbles(cands: list[tuple[float, float, bool]], objects: list[dict], bubbles: list[dict], style: str):
    """给气泡入口挑位置。cands = [(x, y, 看图判定空旷?)]（按优先级）；bubbles = [{slot, label, sub, core}]（按分配顺序）。
    先只用空旷的候选点；不够再用不空旷的（ok=False，调用方可以重画）；还不够就从后往前少放一个非核心入口。
    返回 {"points": {slot: [x, y]}, "dropped": [slot], "ok": bool, "notes": [...]}。"""
    obst = _obstacles(objects, style)

    def solve(entries, allow_busy):
        order = [c for c in cands if c[2]] + ([c for c in cands if not c[2]] if allow_busy else [])

        def dfs(i, placed, used):
            if i == len(entries):
                return placed
            b = entries[i]
            for k, (x, y, _e) in enumerate(order):
                if k in used:
                    continue
                e = {"type": "bubble", "label": b.get("label", ""), "sub": b.get("sub", ""), "x": float(x), "y": float(y)}
                e["y"] = max(e["y"], min_center_y(e, style))
                if bubble_problems(e, obst + [("气泡", q) for q in placed.values()], style):
                    continue
                r = dfs(i + 1, {**placed, b["slot"]: e}, used | {k})
                if r is not None:
                    return r
            return None

        return dfs(0, {}, frozenset())

    entries = list(bubbles)
    dropped, notes = [], []
    while True:
        got = solve(entries, False)
        ok = got is not None
        if got is None:
            got = solve(entries, True)
            if got is not None:
                notes.append("空旷的气泡位不够，用了看图判定不空旷的候选点")
        if got is not None:
            return {"points": {s: [round(e["x"], 1), round(e["y"], 1)] for s, e in got.items()},
                    "dropped": dropped, "ok": ok and not dropped, "notes": notes}
        victim = next((b for b in reversed(entries) if not b.get("core")), None)
        if victim is None:
            notes.append("气泡位怎么都摆不下（核心入口也放不下），按候选点顺序硬放")
            pts = {b["slot"]: [float(c[0]), float(c[1])] for b, c in zip(entries, cands)}
            return {"points": pts, "dropped": dropped, "ok": False, "notes": notes}
        entries.remove(victim)
        dropped.append(victim["slot"])
        notes.append(f"候选点不够，少放一个非核心入口（{victim.get('label', victim['slot'])}）")
