"""通用场景（packs/k12-ai/scenes/_defaults.yaml）的专属插画：没有专属场景的课、暂未收录的课都用它。

  python tools/scenegen/default_art.py --style kid|teen|both [--tries 4] [--pick N]

- 构图沿用 layouts.py 的模板槽位（只读）：kid = k-sign-board（左木告示牌 obj1 / 右画架黑板 obj2 + 天空气泡位），
  teen = t-glass-tablet（左磨砂玻璃板 obj1 / 右工作台平板 obj2 + 上方气泡位）。画面中间是中性的、不指向具体知识点的内容。
- 生图 gpt-image-2.6-sunburst（medium，1536×1024）→ 看图模型（gpt-6-luna，本文件自带的检测说明）检测两个物件的写字面框 + 空旷的气泡点；
  不合格重画，最多 --tries 次，取最好的一张。
- 产物：packs/k12-ai/scenes/_defaults/img/default-<style>.webp（≤ 400 KB）；原图 / 检测结果 / 叠加图在 data/scenegen/defaults/。
  检测到的框打印出来，人看过后抄进 _defaults.yaml（不自动改 yaml）。旧图（scene-dtree.webp 等）不动。
- 只读用 scenegen 的 common / images / layouts；密钥由 app.config 读，不打印。
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import layouts  # noqa: E402
from common import CHECK_MODEL, PACK_DIR, ROOT, RUN, WORK, image_input, read_json, respond_json, to_webp, write_json  # noqa: E402
from images import gen_image, overlay  # noqa: E402

WORK_DIR = WORK / "defaults"
OUT_DIR = PACK_DIR / "scenes" / "_defaults" / "img"

LAYOUT = {"kid": "k-sign-board", "teen": "t-glass-tablet"}
NEED_BUBBLES = {"kid": 3, "teen": 4}     # _defaults.yaml 里 bubble 入口的个数（kid：玩一玩 / 听故事 / 考考你；teen：看演示 / 动手做 / 测一测 / 写代码）

SUBJECT = {
    "kid": (
        "Little Lamp's cheerful outdoor exploration camp, a small open-air classroom in a sunny meadow at the edge of a friendly "
        "forest: a cozy orange tent, a few small wooden stools around a low round picnic table with a closed book, a magnifying "
        "glass, a small globe, colored pencils in a cup and a potted sprout, a kite in the sky, butterflies and flowers. "
        "Neutral and welcoming, not about any specific lesson topic: no arrows, no numbers, no charts, no characters, no people, no animals"
    ),
    "teen": (
        "A calm, general-purpose AI lab and study studio at dusk: a long wooden desk with a closed laptop and a desk lamp, "
        "bookshelves with neatly arranged books, a small white robotic arm on a side table, a few circuit-board and gear "
        "decorations, indoor plants, large windows showing a soft city skyline and evening sky, warm lamp light. "
        "The middle of the room is an open, uncluttered tiled floor in front of the windows, so the upper half of the windows "
        "shows calm open evening sky. The room is completely EMPTY of people: absolutely no humans, no student, no character, "
        "no figure, no mascot. Neutral, not about any specific topic: no charts, no diagrams, no arrows, no numbers"
    ),
}


CHECK_INSTR = """你是游戏美术的质检员。给你一张游戏场景插画，坐标一律用**占整张图宽 / 高的百分比**（0～100，左上角为原点）。
1. 对每个"物件"：判断画里有没有它；有的话给出它**可以写字的表面**（板面 / 屏幕，不含柱子、支架、边框）的外接框 [x, y, w, h]，
   框要尽量贴合，宁小勿大；并判断表面是否**空白**（没有文字、数字、图形）。
2. 对每个"气泡候选点"：判断以该点为中心、半径约 6% 宽度的圆形区域是否比较空旷（天空、墙面、草地这类背景），放一个半透明气泡按钮
   不会挡住主要物件。
3. 用一句话评价画面里有没有文字、字母、数字（不该有）。
只输出 JSON：{"objects": {"obj1": {"found": true, "box": [x, y, w, h], "blank": true}, ...},
"bubbles": [{"i": 0, "empty": true}, ...], "text_in_image": "无 / 有：……"}"""

Y_MIN, Y_MAX, LAMP_X, LAMP_Y = 18.0, 88.0, 30.0, 65.0


async def check_hotspots(raw: bytes, lid: str, need_obj: list[str], need_bubbles: int) -> dict:
    lay = layouts.LAYOUTS[lid]
    lines = ["物件："]
    for sid, o in lay["objects"].items():
        b = o["box"]
        lines.append(f"- {sid}：{o['what']}（设计位置大约 x {b[0]:g}～{b[0] + b[2]:g}%，y {b[1]:g}～{b[1] + b[3]:g}%）")
    lines.append("气泡候选点（序号: x%, y%）：")
    lines += [f"- {i}: ({x}, {y})" for i, (x, y) in enumerate(lay["bubbles"])]
    res = await respond_json(
        CHECK_MODEL, CHECK_INSTR,
        [{"role": "user", "content": [{"type": "input_text", "text": "\n".join(lines)}, image_input(raw)]}],
        kind="default-check", effort="low",
        check=lambda r: [] if isinstance(r, dict) and isinstance(r.get("objects"), dict) else ["要 objects"],
    )
    ok, notes, objs = True, [], {}
    for sid in need_obj:
        o = (res.get("objects") or {}).get(sid) or {}
        try:
            x, y, w, h = (float(v) for v in o.get("box") or [])
        except (TypeError, ValueError):
            x = y = w = h = 0.0
        if not o.get("found") or w < 6 or h < 6:
            ok = False
            notes.append(f"{sid} 没找到（{lay['objects'][sid]['what']}）")
            continue
        if y < Y_MIN or y > Y_MAX or y + h > 99 or (x < LAMP_X and y + h > LAMP_Y):
            ok = False
            notes.append(f"{sid} 检测框 {[x, y, w, h]} 不能用（落在禁区）")
        if o.get("blank") is False:
            notes.append(f"{sid} 表面不是空白")
        objs[sid] = [round(x, 1), round(y, 1), round(w, 1), round(h, 1)]
    empties = {int(b.get("i", -1)) for b in res.get("bubbles") or [] if isinstance(b, dict) and b.get("empty")}

    def inside(p, b):
        return b[0] - 4 <= p[0] <= b[0] + b[2] + 4 and b[1] - 4 <= p[1] <= b[1] + b[3] + 4

    pts = [p for i, p in enumerate(lay["bubbles"]) if i in empties and not any(inside(p, b) for b in objs.values())]
    # 互相留开（气泡直径约 9% 宽）
    picked: list = []
    for p in pts:
        if all(abs(p[0] - q[0]) >= 12 or abs(p[1] - q[1]) >= 12 for q in picked):
            picked.append(p)
    if len(picked) < need_bubbles:
        ok = False
        notes.append(f"空旷的气泡点只有 {len(picked)} 个，需要 {need_bubbles} 个")
    txt = str(res.get("text_in_image") or "")
    if txt and not txt.startswith("无"):
        notes.append(f"画里有字：{txt[:60]}")
    return {"ok": ok, "objects": objs, "bubbles": picked, "notes": notes, "raw": res}


def score(chk: dict) -> float:
    s = 100.0 - 8 * len([n for n in chk["notes"] if "没找到" in n or "不能用" in n or "只有" in n])
    s -= 3 * len([n for n in chk["notes"] if "不是空白" in n or "有字" in n])
    s -= 1 * len([n for n in chk["notes"] if "差得远" in n])
    return s


def finalize(style: str, k: int) -> None:
    raw = (WORK_DIR / f"{style}-try{k}.png").read_bytes()
    out = OUT_DIR / f"default-{style}.webp"
    size = to_webp(raw, out)
    res = read_json(WORK_DIR / f"{style}-try{k}.json", {})
    RUN.note("defaults", f"{style} 用第 {k} 次 → {out.relative_to(ROOT)} {size[0]}×{size[1]} {round(out.stat().st_size / 1024)} KB")
    print(json.dumps({"style": style, "try": k, "objects": res.get("objects"), "bubbles": res.get("bubbles"),
                      "notes": res.get("notes")}, ensure_ascii=False))


async def run_style(style: str, tries: int) -> None:
    WORK_DIR.mkdir(parents=True, exist_ok=True)
    lid = LAYOUT[style]
    prompt = layouts.scene_prompt(lid, SUBJECT[style])
    done = [int(p.stem.split("try")[1]) for p in WORK_DIR.glob(f"{style}-try*.png") if p.stem.split("try")[1].isdigit()]
    start = 1 + max(done or [0])
    best: tuple[float, int] | None = None
    for k in range(start, start + tries):
        RUN.note("defaults", f"{style} 画第 {k} 张（{lid}）")
        raw = await gen_image(prompt, kind="default-scene")
        (WORK_DIR / f"{style}-try{k}.png").write_bytes(raw)
        chk = await check_hotspots(raw, lid, ["obj1", "obj2"], NEED_BUBBLES[style])
        s = score(chk)
        write_json(WORK_DIR / f"{style}-try{k}.json", {"score": s, "ok": chk["ok"], "objects": chk["objects"],
                                                       "bubbles": chk["bubbles"], "notes": chk["notes"], "raw": chk["raw"],
                                                       "prompt": prompt})
        ents = [{"type": "object", "x": b[0], "y": b[1], "w": b[2], "h": b[3], "label": sid, "sub": ""} for sid, b in chk["objects"].items()]
        ents += [{"type": "bubble", "x": p[0], "y": p[1], "label": f"b{i + 1}", "sub": ""} for i, p in enumerate(chk["bubbles"])]
        overlay(raw, ents, WORK_DIR / f"{style}-try{k}-overlay.png")
        RUN.note("defaults", f"{style} 第 {k} 张 {'合格' if chk['ok'] else '不合格'} 得分 {s}", notes="；".join(chk["notes"]) or "-")
        if best is None or s > best[0]:
            best = (s, k)
        if chk["ok"] and s >= 97:
            break
    if best:
        finalize(style, best[1])


async def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="通用场景插画（_defaults.yaml）")
    ap.add_argument("--style", default="both", choices=["kid", "teen", "both"])
    ap.add_argument("--tries", type=int, default=4)
    ap.add_argument("--pick", type=int, default=0, help="不画，直接把第 N 次的图转成 webp 输出")
    a = ap.parse_args(argv)
    styles = ["kid", "teen"] if a.style == "both" else [a.style]
    RUN.args = vars(a)
    try:
        if a.pick:
            for s in styles:
                finalize(s, a.pick)
        else:
            await asyncio.gather(*(run_style(s, max(1, min(4, a.tries))) for s in styles))
    finally:
        if RUN.calls:
            p = RUN.save()
            print(f"日志：{p.relative_to(ROOT)}  花费估计 ${RUN.totals()['usd']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
