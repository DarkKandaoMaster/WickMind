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
