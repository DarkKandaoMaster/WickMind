"""首页"小灯的家"整屏插画（游戏版 K12 首页）：kid = 白天山坡上的树屋小院，teen = 夜晚山顶小天文台内景。

  python tools/scenegen/home_art.py --style kid|teen|both [--tries 4] [--pick N] [--recheck N]

- 生图：gpt-image-2.6-sunburst（common.IMAGE_MODEL，quality medium），1536×1024；物件位置预先写进提示词，写字面留白不画字。
- 看图校验：gpt-6-luna 返回各物件"写字面"的实际框（插画百分比），校验位置 / 大小 / 禁区（顶 16% 有 HUD，底 8% 被 cover 裁掉，
  左下到中间那块地面留给小灯和字幕）；不合格重画，最多 --tries 次（一张约 0.1～0.2 美元），取最好的一张。
- 产物：frontend/public/game/home-<style>.webp（长边 ≤ 1920，≤ 400 KB）；每次尝试的原图、检测结果、叠加框图在 data/scenegen/home/。
  检测到的框打印出来，人看过后写进 frontend/src/components/game/home-layout.ts（不自动改前端代码）。
- 只读用 scenegen 的 common / images（生图封装、webp、叠加图），不改它们；密钥由 app.config 读，不打印。
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from common import CHECK_MODEL, ROOT, RUN, WORK, image_input, read_json, respond_json, to_webp, write_json  # noqa: E402
from images import gen_image, overlay  # noqa: E402
from layouts import STYLE_PREFIX  # noqa: E402

OUT_DIR = ROOT / "frontend" / "public" / "game"
HOME_WORK = WORK / "home"

# 物件：id → (检测说明, 设计框 [x, y, w, h])；sign / map / plaque / cork 要的是"写字面"，telescope / cabinet 要整个物件
OBJECTS = {
    "kid": {
        "sign": ("中间偏上那块最大的空白木头告示牌的板面（不含柱子和边框）", [30, 18, 30, 34]),
        "map": ("左边画架上展开的藏宝图卷轴的纸面", [3, 20, 21, 35]),
        "telescope": ("木头三脚架上的黄铜望远镜（整个望远镜 + 三脚架）", [63, 18, 17, 38]),
        "cabinet": ("右边放奖杯奖牌的木头奖杯柜（整个柜子）", [81, 22, 16, 40]),
        "plaque": ("奖杯柜顶上那块空白木牌的板面", [81, 22, 16, 7]),
        "cork": ("右下角软木布告栏的软木板面（不含木框和腿）", [55, 63, 40, 26]),
    },
    "teen": {
        "sign": ("中间偏上墙上那块最大的发光空白显示屏的屏幕面", [30, 18, 30, 34]),
        "map": ("左边墙上钉着的星图 / 路线图羊皮纸的纸面", [3, 20, 21, 35]),
        "telescope": ("指向天窗的大型天文望远镜（整个望远镜 + 支架）", [63, 18, 17, 38]),
        "cabinet": ("右边放奖杯奖牌的玻璃展示柜（整个柜子）", [81, 22, 16, 40]),
        "plaque": ("展示柜顶上那块空白深色铭牌的板面", [81, 22, 16, 7]),
        "cork": ("右下角软木钉板的软木板面（不含边框）", [55, 63, 40, 26]),
    },
}

GROUND = [6, 64, 46, 28]   # 小灯 + 字幕气泡要用的空地（插画百分比）

PROMPTS = {
    "kid": (
        "Wide 3:2 game home-screen illustration, bright daytime: the cozy front yard of Little Lamp's treehouse on top of a gentle "
        "grassy hill; a friendly wooden treehouse built in a big leafy tree in the upper-middle background, soft blue sky with a few "
        "round clouds, small flowers, a low picket fence, warm sunshine, cheerful and round shapes. "
        "Objects at fixed positions (every writing surface is completely blank: no letters, no numbers, no symbols): "
        "1) CENTER-TOP, the largest object: a big blank wooden signboard with a chunky rounded wooden frame standing on two thick posts "
        "in front of the treehouse; its plain light-wood board face fills roughly x 30-60% and y 18-52% of the frame. "
        "2) LEFT: a big unrolled treasure-map scroll clipped on a wooden easel, showing only a faint dotted trail, tiny hills and trees "
        "doodles and a little X, absolutely no letters; the paper fills roughly x 3-24% and y 20-55%. "
        "3) RIGHT OF CENTER: a big shiny brass telescope on a wooden tripod standing on a small wooden platform, pointing up at the sky; "
        "it occupies roughly x 63-80% and y 18-56%. "
        "4) FAR RIGHT: a cute wooden trophy shelf cabinet with golden trophies, medals and star badges on its shelves, topped by a wide "
        "blank wooden plaque board; the cabinet occupies roughly x 81-97% and y 22-62%, the plaque its top 7%. "
        "5) LOWER RIGHT: a wide blank cork bulletin board in a wooden frame on two short legs, with a few colorful push pins but NO papers "
        "on it; the cork surface fills roughly x 55-95% and y 63-89%. "
        "Keep a large clean patch of open, flat, low-detail grass ground in the lower-left and lower-middle (x 5-52%, y 62-96%) with "
        "nothing on it, reserved for a mascot character and a speech bubble. Keep the top 12% simple (sky and leaves only). "
        "No people, no characters, no animals, no text anywhere."
    ),
    "teen": (
        "Wide 3:2 game home-screen illustration, night: the interior of a small cozy stargazing studio / observatory on a hilltop; "
        "a large curved panoramic window and an open dome slit show a deep-blue starry night sky with a faint milky way; warm amber "
        "lamp light inside, wooden floor, deep navy blue and warm golden light palette, mature flat illustration. "
        "Objects at fixed positions (every writing surface is completely blank: no letters, no numbers, no symbols, no UI): "
        "1) CENTER-TOP, the largest object: a large wall-mounted display screen with a thin dark bezel, glowing soft blue-white and "
        "completely empty; the screen fills roughly x 30-60% and y 18-52% of the frame. "
        "2) LEFT: a large blank parchment star map pinned on the wall, with only faint dotted routes and small constellation dots, "
        "absolutely no letters; the parchment fills roughly x 3-24% and y 20-55%. "
        "3) RIGHT OF CENTER: a big professional telescope on a sturdy mount pointing up toward the dome slit; it occupies roughly "
        "x 63-80% and y 18-56%. "
        "4) FAR RIGHT: a tall glass display cabinet with softly lit trophies, medals and badges on its shelves, topped by a wide blank "
        "dark plaque; the cabinet occupies roughly x 81-97% and y 22-62%, the plaque its top 7%. "
        "5) LOWER RIGHT: a wide blank cork pinboard in a slim frame on a low wooden cabinet, with a few pins but NO papers on it; the "
        "cork surface fills roughly x 55-95% and y 63-89%. "
        "Keep a large clean patch of empty, plain, low-detail floor in the lower-left and lower-middle (x 5-52%, y 62-96%) with "
        "nothing on it, reserved for a mascot character and a speech bubble. Keep the top 12% simple (dome and sky). "
        "No people, no characters, no text anywhere."
    ),
}

CHECK_INSTR = """你是游戏美术的质检员。给你一张游戏首页插画，坐标一律用**占整张图宽 / 高的百分比**（0～100，左上角为原点）。
1. 对每个"物件"：判断画里有没有它；有的话给出要求的外接框 [x, y, w, h]（左上角 + 宽高），框要尽量贴合，宁小勿大。
   对写字面（板面 / 纸面 / 屏幕 / 铭牌 / 软木板），还要判断表面是否**空白**（没有文字、数字、图形；软木板上只有图钉算空白）。
2. 判断"空地"区域里是否只有地面 / 地板 / 草地（没有物件、家具、人物），给 true / false 和一句说明。
3. 用一句话评价画面里有没有文字、字母、数字（不该有）。
只输出 JSON：{"objects": {"sign": {"found": true, "box": [x, y, w, h], "blank": true}, ...},
"ground": {"empty": true, "note": "……"}, "text_in_image": "无 / 有：……"}"""


def check_prompt(style: str) -> str:
    lines = ["物件："]
    for oid, (what, b) in OBJECTS[style].items():
        lines.append(f"- {oid}：{what}（设计位置大约 x {b[0]:g}～{b[0] + b[2]:g}%，y {b[1]:g}～{b[1] + b[3]:g}%）")
    g = GROUND
    lines.append(f"空地：x {g[0]}～{g[0] + g[2]}%，y {g[1]}～{g[1] + g[3]}%")
    return "\n".join(lines)


def _box(o: dict) -> list[float] | None:
    try:
        x, y, w, h = (float(v) for v in o.get("box") or [])
    except (TypeError, ValueError):
        return None
    return [round(x, 1), round(y, 1), round(w, 1), round(h, 1)]


def judge(style: str, res: dict) -> tuple[float, list[str], dict]:
    """打分（越大越好）+ 问题列表 + 物件框。硬问题扣 10，软问题扣 2。"""
    objs = res.get("objects") or {}
    boxes, notes, score = {}, [], 100.0
    for oid, (what, tmpl) in OBJECTS[style].items():
        o = objs.get(oid) or {}
        b = _box(o) if o.get("found") else None
        if not b:
            notes.append(f"{oid} 没找到")
            score -= 10
            continue
        boxes[oid] = b
        x, y, w, h = b
        if oid in ("sign", "map", "plaque", "cork") and o.get("blank") is False:
            notes.append(f"{oid} 表面不空白")
            score -= 6
        if oid in ("sign", "map", "telescope", "plaque") and y < 15:
            notes.append(f"{oid} 太靠上（y {y}）会被顶栏挡")
            score -= 8
        if y + h > 93:
            notes.append(f"{oid} 太靠下（到 {y + h:.0f}%）会被裁")
            score -= 6
        if oid == "sign" and (w < 22 or h < 22):
            notes.append(f"sign 太小（{w}×{h}）")
            score -= 10
        if oid == "cork" and (w < 26 or h < 17):
            notes.append(f"cork 太小（{w}×{h}）")
            score -= 10
        if oid == "map" and (w < 12 or h < 18):
            notes.append(f"map 太小（{w}×{h}）")
            score -= 6
        # 压到小灯空地（左下到中间）
        gx, gy, gw, gh = GROUND
        ix = max(0.0, min(x + w, gx + gw) - max(x, gx))
        iy = max(0.0, min(y + h, gy + gh) - max(y, gy))
        if ix * iy > 0.25 * w * h and oid != "cork":
            notes.append(f"{oid} 压到小灯的空地")
            score -= 6
    g = res.get("ground") or {}
    if g.get("empty") is False:
        notes.append(f"空地不空：{g.get('note', '')[:40]}")
        score -= 5
    txt = str(res.get("text_in_image") or "")
    if txt and not txt.startswith("无"):
        notes.append(f"画里有字：{txt[:50]}")
        score -= 4
    return score, notes, boxes


async def check(style: str, raw: bytes) -> dict:
    res = await respond_json(
        CHECK_MODEL, CHECK_INSTR,
        [{"role": "user", "content": [{"type": "input_text", "text": check_prompt(style)}, image_input(raw)]}],
        kind="home-check", effort="low",
        check=lambda r: [] if isinstance(r, dict) and isinstance(r.get("objects"), dict) else ["要 objects"],
    )
    score, notes, boxes = judge(style, res)
    return {"score": score, "notes": notes, "boxes": boxes, "raw": res}


def save_overlay(style: str, k: int, raw: bytes, boxes: dict) -> None:
    entries = [{"type": "object", "x": b[0], "y": b[1], "w": b[2], "h": b[3], "label": oid, "sub": ""} for oid, b in boxes.items()]
    g = GROUND
    entries.append({"type": "object", "x": g[0], "y": g[1], "w": g[2], "h": g[3], "label": "空地", "sub": "小灯"})
    overlay(raw, entries, HOME_WORK / f"{style}-try{k}-overlay.png")


def finalize(style: str, k: int) -> None:
    raw = (HOME_WORK / f"{style}-try{k}.png").read_bytes()
    out = OUT_DIR / f"home-{style}.webp"
    size = to_webp(raw, out, long_side=1920, max_kb=400)
    res = read_json(HOME_WORK / f"{style}-try{k}.json", {})
    RUN.note("home", f"{style} 用第 {k} 次 → {out.relative_to(ROOT)} {size[0]}×{size[1]} {round(out.stat().st_size / 1024)} KB")
    print(json.dumps({"style": style, "try": k, "boxes": res.get("boxes"), "notes": res.get("notes")}, ensure_ascii=False))


async def run_style(style: str, tries: int) -> None:
    HOME_WORK.mkdir(parents=True, exist_ok=True)
    prompt = STYLE_PREFIX[style] + PROMPTS[style]
    best: tuple[float, int] | None = None
    start = 1 + max([int(p.stem.split("try")[1]) for p in HOME_WORK.glob(f"{style}-try*.png") if p.stem.split("try")[1].isdigit()] or [0])
    for k in range(start, start + tries):
        RUN.note("home", f"{style} 画第 {k} 张")
        raw = await gen_image(prompt, kind="home")
        (HOME_WORK / f"{style}-try{k}.png").write_bytes(raw)
        chk = await check(style, raw)
        write_json(HOME_WORK / f"{style}-try{k}.json", {**chk, "prompt": prompt})
        save_overlay(style, k, raw, chk["boxes"])
        RUN.note("home", f"{style} 第 {k} 张得分 {chk['score']}", notes="；".join(chk["notes"]) or "-")
        if best is None or chk["score"] > best[0]:
            best = (chk["score"], k)
        if chk["score"] >= 96:
            break
    if best:
        finalize(style, best[1])


async def recheck(style: str, k: int) -> None:
    raw = (HOME_WORK / f"{style}-try{k}.png").read_bytes()
    chk = await check(style, raw)
    prev = read_json(HOME_WORK / f"{style}-try{k}.json", {})
    write_json(HOME_WORK / f"{style}-try{k}.json", {**chk, "prompt": prev.get("prompt", "")})
    save_overlay(style, k, raw, chk["boxes"])
    print(json.dumps({"style": style, "try": k, "score": chk["score"], "boxes": chk["boxes"], "notes": chk["notes"]}, ensure_ascii=False))


async def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="首页整屏插画（小灯的家）")
    ap.add_argument("--style", default="both", choices=["kid", "teen", "both"])
    ap.add_argument("--tries", type=int, default=4, help="最多画几次（每张约 0.1～0.2 美元）")
    ap.add_argument("--pick", type=int, default=0, help="不画，直接把第 N 次的图转成 webp 输出")
    ap.add_argument("--recheck", type=int, default=0, help="不画，重新看图校验第 N 次的图")
    a = ap.parse_args(argv)
    styles = ["kid", "teen"] if a.style == "both" else [a.style]
    RUN.args = vars(a)
    try:
        if a.pick:
            for s in styles:
                finalize(s, a.pick)
        elif a.recheck:
            for s in styles:
                await recheck(s, a.recheck)
        else:
            await asyncio.gather(*(run_style(s, max(1, min(4, a.tries))) for s in styles))
    finally:
        if RUN.calls:
            p = RUN.save()
            print(f"日志：{p.relative_to(ROOT)}  花费估计 ${RUN.totals()['usd']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
