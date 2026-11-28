"""第 2 步 插画：场景图（+ 讲义卡片小插图、单元地图）→ webp → 看图校验热区。

- 场景图：gpt-image-2.6-sunburst，1536×1024，quality medium，提示词 = 画风前缀 + 本课主体 + 构图模板的物件位置；
  存 packs/k12-ai/scenes/<tb>/img/<lesson>.webp（≤ 400 KB）。并发 ≤ 4。
- 热区校验：gpt-6-luna 看图，返回每个物件写字面的实际框、各气泡候选点附近是否空旷；
  物件找不到 / 框落在禁区 / 能用的气泡点不够 → 重画一次；再不行记问题（坐标仍按模板）。
  物件找到了但位置和模板有偏差 → 用检测到的框（夹到合法范围）。气泡按优先级挑空旷的候选点。
  叠加图（插画 + 热区框 + 入口文字）存 data/scenegen/<tb>/overlays/<lesson>.png 供人看。
- 讲义卡片 image：1024×1024 小插图 img/<lesson>-c<k>.webp。
- 地图（--maps，单元没有 maps/<unit>.yaml 时）：画 n 个台子的闯关地图，luna 返回台子中心坐标（按路径顺序），写地图 yaml。
"""

from __future__ import annotations

import asyncio
import base64
import io
import time
from pathlib import Path

import layouts
from common import (
    CHECK_MODEL, GEN_MARK, IMAGE_MODEL, IMAGE_QUALITY, PACK_DIR, RUN, WORK, Flow, client, dump_yaml, image_input,
    is_generated, lesson_work, light_pack, read_json, respond_json, sha, style_of, to_webp, write_json, write_text,
)
from plan import load_plan

_img_sem = asyncio.Semaphore(4)
Y_MIN, Y_MAX = 18.0, 88.0
LAMP_X, LAMP_Y = 30.0, 65.0


async def gen_image(prompt: str, size: str = "1536x1024", kind: str = "image") -> bytes:
    async with _img_sem:
        t0 = time.time()
        r = await client().images.generate(model=IMAGE_MODEL, prompt=prompt, size=size, quality=IMAGE_QUALITY, n=1)
        RUN.usage(kind, IMAGE_MODEL, images=1, secs=round(time.time() - t0, 1))
    return base64.b64decode(r.data[0].b64_json)


# ---------------------------------------------------------------- 热区校验
CHECK_INSTR = """你是游戏美术的质检员。给你一张游戏场景插画，坐标一律用**占整张图宽 / 高的百分比**（0～100，左上角为原点）。
1. 对每个"物件"：判断画里有没有它；有的话给出它**可以写字的表面**（板面 / 纸面 / 屏幕，不含柱子和支架）的外接框 [x, y, w, h]（左上角 + 宽高）。
   框要尽量贴合，宁小勿大。还要判断表面上是否**空白**（没有文字、数字、图形）。
2. 对每个"气泡候选点"：判断以该点为中心、半径约 6% 宽度的圆形区域是否比较空旷（天空、墙面、草地这类背景），
   放一个半透明气泡按钮不会挡住人物 / 动物 / 主要物件。
3. 用一句话评价画面里有没有文字、字母、数字（不该有）。
只输出 JSON：{"objects": {"obj1": {"found": true, "box": [x, y, w, h], "blank": true}, ...},
"bubbles": [{"i": 0, "empty": true}, ...], "text_in_image": "无 / 有：……"}"""


def check_prompt(layout_id: str) -> str:
    lay = layouts.LAYOUTS[layout_id]
    lines = ["物件："]
    for sid, o in lay["objects"].items():
        b = o["box"]
        lines.append(f"- {sid}：{o['what']}（设计位置大约 x {b[0]:g}～{b[0] + b[2]:g}%，y {b[1]:g}～{b[1] + b[3]:g}%）")
    lines.append("气泡候选点（序号: x%, y%）：")
    for i, (x, y) in enumerate(lay["bubbles"]):
        lines.append(f"- {i}: ({x}, {y})")
    return "\n".join(lines)


def _clamp_box(box: list[float]) -> list[float] | None:
    """检测框 → 合法入口框（y 在 18～88，不压小灯区，不出图）；不行返回 None。"""
    try:
        x, y, w, h = (float(v) for v in box)
    except (TypeError, ValueError):
        return None
    if w < 6 or h < 6:
        return None
    if y < Y_MIN:
        h -= Y_MIN - y
        y = Y_MIN
    if y + h > 99:
        h = 99 - y
    if x < 0:
        w += x
        x = 0.5
    if x + w > 99.5:
        w = 99.5 - x
    if h < 8 or w < 8 or y > Y_MAX:
        return None
    if x < LAMP_X and y + h > LAMP_Y:
        h = LAMP_Y - y - 0.5
        if h < 8:
            return None
    return [round(x, 1), round(y, 1), round(w, 1), round(h, 1)]


def _iou(a: list[float], b: list[float]) -> float:
    ax2, ay2, bx2, by2 = a[0] + a[2], a[1] + a[3], b[0] + b[2], b[1] + b[3]
    iw = max(0.0, min(ax2, bx2) - max(a[0], b[0]))
    ih = max(0.0, min(ay2, by2) - max(a[1], b[1]))
    inter = iw * ih
    return inter / (a[2] * a[3] + b[2] * b[3] - inter + 1e-9)


async def check_hotspots(raw: bytes, layout_id: str, need_obj: list[str], need_bubbles: int) -> dict:
    """返回 {ok, objects: {slot: box}, bubbles: [[x, y]...], notes: [...], raw}。"""
    lay = layouts.LAYOUTS[layout_id]
    res = await respond_json(
        CHECK_MODEL, CHECK_INSTR,
        [{"role": "user", "content": [{"type": "input_text", "text": check_prompt(layout_id)}, image_input(raw)]}],
        kind="image-check", effort="low",
        check=lambda r: [] if isinstance(r, dict) and isinstance(r.get("objects"), dict) else ["要 objects"],
    )
    notes, objs = [], {}
    ok = True
    for sid in need_obj:
        tmpl = lay["objects"][sid]["box"]
        o = (res.get("objects") or {}).get(sid) or {}
        if not o.get("found"):
            ok = False
            notes.append(f"{sid} 没找到（{lay['objects'][sid]['what']}）")
            objs[sid] = tmpl
            continue
        box = _clamp_box(o.get("box") or [])
        if box is None:
            ok = False
            notes.append(f"{sid} 检测框 {o.get('box')} 不能用（太小或落在禁区）")
            objs[sid] = tmpl
            continue
        if not o.get("blank", True):
            notes.append(f"{sid} 表面不是空白")
        iou = _iou(box, tmpl)
        if iou < 0.15:
            notes.append(f"{sid} 位置和模板差得远（IoU {iou:.2f}），用检测框")
        objs[sid] = box
    empties = {int(b.get("i", -1)) for b in res.get("bubbles") or [] if b.get("empty")}
    pts = [p for i, p in enumerate(lay["bubbles"]) if i in empties]
    # 去掉和物件框重叠的点
    def inside(p, box):
        return box[0] - 4 <= p[0] <= box[0] + box[2] + 4 and box[1] - 4 <= p[1] <= box[1] + box[3] + 4

    pts = [p for p in pts if not any(inside(p, b) for b in objs.values())]
    if len(pts) < need_bubbles:
        ok = False
        notes.append(f"空旷的气泡点只有 {len(pts)} 个，需要 {need_bubbles} 个")
        rest = [p for p in lay["bubbles"] if p not in pts and not any(inside(p, b) for b in objs.values())]
        pts += rest
    txt = str(res.get("text_in_image") or "")
    if txt and not txt.startswith("无"):
        notes.append(f"画里有字：{txt[:60]}")
    return {"ok": ok, "objects": objs, "bubbles": pts[:max(need_bubbles, 0)], "notes": notes, "raw": res}


def overlay(raw: bytes, entries: list[dict], out: Path) -> None:
    """插画 + 入口框 / 气泡 + 文字（PNG，人审用）。"""
    from PIL import Image, ImageDraw, ImageFont

    im = Image.open(io.BytesIO(raw)).convert("RGB")
    W, H = im.size
    d = ImageDraw.Draw(im, "RGBA")
    font = None
    for f in ("/System/Library/Fonts/PingFang.ttc", "/System/Library/Fonts/STHeiti Medium.ttc",
              "/System/Library/Fonts/Hiragino Sans GB.ttc"):
        try:
            font = ImageFont.truetype(f, 26)
            break
        except OSError:
            continue
    # 禁区
    d.rectangle([0, 0, W, H * Y_MIN / 100], fill=(255, 0, 0, 40))
    d.rectangle([0, H * 0.92, W, H], fill=(255, 0, 0, 40))
    d.rectangle([0, H * LAMP_Y / 100, W * LAMP_X / 100, H], fill=(255, 160, 0, 60))
    for e in entries:
        x, y = e["x"] / 100 * W, e["y"] / 100 * H
        label = f"{e.get('label', '')} · {e.get('sub', '')}"
        if e["type"] == "object":
            w, h = e["w"] / 100 * W, e["h"] / 100 * H
            d.rectangle([x, y, x + w, y + h], outline=(255, 40, 40, 255), width=4)
            d.text((x + 6, y + 6), label, fill=(255, 255, 255, 255), font=font, stroke_width=3, stroke_fill=(0, 0, 0, 255))
        else:
            r = 0.055 * W
            d.ellipse([x - r, y - r * 0.8, x + r, y + r * 0.8], outline=(40, 120, 255, 255), width=4, fill=(255, 255, 255, 70))
            d.text((x - r + 8, y - 14), label, fill=(255, 255, 255, 255), font=font, stroke_width=3, stroke_fill=(0, 0, 0, 255))
    out.parent.mkdir(parents=True, exist_ok=True)
    im.save(out, "PNG")


def slot_entries(plan: dict, objs: dict, bubbles: list) -> dict[str, dict]:
    """槽位 → 入口坐标（object：左上角 + 宽高；bubble：中心）。气泡按 b1～b4 的顺序分配校验过的点。"""
    lay = layouts.LAYOUTS[plan["layout"]]
    out: dict[str, dict] = {}
    bslots = sorted({a["slot"] for a in plan["activities"] if a["slot"].startswith("b")})
    for sid, o in lay["objects"].items():
        box = objs.get(sid) or o["box"]
        out[sid] = {"type": "object", "x": box[0], "y": box[1], "w": box[2], "h": box[3], "skin": o["skin"]}
    pts = list(bubbles) or lay["bubbles"]
    for k, sid in enumerate(bslots):
        p = pts[k] if k < len(pts) else lay["bubbles"][k]
        out[sid] = {"type": "bubble", "x": float(p[0]), "y": float(p[1])}
    return out


async def scene_for_lesson(tb, lesson, *, force: bool) -> dict | None:
    pd = load_plan(tb.id, lesson.id)
    if not pd:
        RUN.note("images", f"{lesson.id} 没有策划结果，跳过")
        return None
    plan = pd["plan"]
    prompt = layouts.scene_prompt(plan["layout"], plan["image_subject"])
    work = lesson_work(tb.id, lesson.id)
    state_p = work / "images.json"
    state = read_json(state_p, {})
    img_rel = f"img/{lesson.id}.webp"
    img_abs = PACK_DIR / "scenes" / tb.id / img_rel
    used_obj = sorted({a["slot"] for a in plan["activities"] if a["slot"].startswith("obj")})
    n_bub = len({a["slot"] for a in plan["activities"] if a["slot"].startswith("b")})
    key = sha(IMAGE_MODEL, IMAGE_QUALITY, prompt, used_obj, n_bub)
    if not force and state.get("key") == key and img_abs.is_file() and (work / "scene.png").is_file():
        RUN.note("images", f"{lesson.id} 场景图缓存命中")
    else:
        attempts = []
        best = None
        for k in range(2):
            RUN.note("images", f"{lesson.id} 画场景图（第 {k + 1} 次）", layout=plan["layout"])
            raw = await gen_image(prompt, kind="scene")
            (work).mkdir(parents=True, exist_ok=True)
            (work / f"scene-try{k + 1}.png").write_bytes(raw)
            chk = await check_hotspots(raw, plan["layout"], used_obj, n_bub)
            attempts.append({"ok": chk["ok"], "notes": chk["notes"], "raw": chk["raw"]})
            RUN.note("images", f"{lesson.id} 热区校验 {'通过' if chk['ok'] else '不合格'}", notes="；".join(chk["notes"]) or "-")
            if best is None or chk["ok"]:
                best = (raw, chk)
            if chk["ok"]:
                break
        raw, chk = best
        if not chk["ok"]:
            RUN.problem("images", f"{tb.id}/{lesson.id} 场景图两次校验都不合格：{'；'.join(chk['notes'])}")
        (work / "scene.png").write_bytes(raw)
        size = to_webp(raw, img_abs)
        state = {"key": key, "image": img_rel, "size": size, "kb": round(img_abs.stat().st_size / 1024),
                 "ok": chk["ok"], "notes": chk["notes"], "objects": chk["objects"], "bubbles": chk["bubbles"],
                 "attempts": attempts, "prompt": prompt}
        write_json(state_p, state)
    # 卡片小插图
    cards = next((a.get("cards") for a in plan["activities"] if a["kind"] == "notes"), []) or []
    card_imgs = state.get("cards", {})
    for j, c in enumerate(cards, 1):
        v = c.get("visual") if isinstance(c, dict) else None
        if not (isinstance(v, dict) and v.get("kind") == "image"):
            continue
        style = pd["style"]
        cprompt = layouts.STYLE_PREFIX[style] + "Small square spot illustration on a plain light background: " + v["prompt"]
        rel = f"img/{lesson.id}-c{j}.webp"
        absf = PACK_DIR / "scenes" / tb.id / rel
        ck = sha(IMAGE_MODEL, cprompt)
        if not force and card_imgs.get(str(j), {}).get("key") == ck and absf.is_file():
            continue
        RUN.note("images", f"{lesson.id} 卡片 {j} 小插图")
        raw_c = await gen_image(cprompt, size="1024x1024", kind="card")
        to_webp(raw_c, absf, long_side=768, max_kb=120)
        card_imgs[str(j)] = {"key": ck, "image": rel}
    state["cards"] = card_imgs
    entries = slot_entries(plan, state.get("objects") or {}, state.get("bubbles") or [])
    ov = []
    for a in plan["activities"]:
        e = dict(entries[a["slot"]])
        e.update(label=a.get("label", ""), sub=a.get("sub", ""))
        ov.append(e)
    raw = (work / "scene.png").read_bytes()
    overlay(raw, ov, WORK / tb.id / "overlays" / f"{lesson.id}.png")
    state["entries"] = entries
    write_json(state_p, state)
    return state


# ---------------------------------------------------------------- 地图
MAP_INSTR = """你是游戏美术的质检员。给你一张闯关地图插画，坐标用占整张图宽 / 高的百分比（0～100，左上角为原点）。
找出路上所有圆形空台子，按路径从起点（左下）到终点（右上）的顺序给出每个台子**中心**坐标；再找一个适合放"单元宝箱"的空地点（靠近终点）。
只输出 JSON：{"platforms": [[x, y], ...], "chest": [x, y]}"""


async def unit_map(tb, unit, *, force: bool) -> None:
    out = PACK_DIR / "scenes" / tb.id / "maps" / f"{unit.id}.yaml"
    if not is_generated(out):
        RUN.note("images", f"地图 {unit.id} 是手写的，不动")
        return
    pack = light_pack()
    style = style_of(pack.profile(tb.profile))
    n = len(unit.lessons)
    theme_p = WORK / tb.id / f"map-{unit.id}.json"
    state = read_json(theme_p, {})
    theme = state.get("theme")
    if not theme or force:
        theme_obj = await respond_json(
            "gpt-6.2-astra",
            "为学习闯关游戏的单元地图想一个场景主题。只输出 JSON：{\"theme\": \"英文 30～50 词：地图的世界观、地标、植被、天气（不含文字）\", "
            "\"intro\": \"小灯进地图说的一句话（中文 ≤40 字，像样板：欢迎来到排序王国！一关一关闯过去……）\"}",
            f"教材：{tb.label()}《{tb.title}》；单元：{unit.number} {unit.title}；课：{'、'.join(l.title for l in unit.lessons)}；画风：{style}",
            kind="map-theme",
        )
        theme, state["intro"] = theme_obj["theme"], theme_obj.get("intro", "")
    prompt = layouts.STYLE_PREFIX[style] + layouts.MAP_PROMPT.format(n=n, theme=theme)
    key = sha(prompt)
    img_rel = f"img/map-{unit.id}.webp"
    img_abs = PACK_DIR / "scenes" / tb.id / img_rel
    if not force and state.get("key") == key and img_abs.is_file() and out.is_file():
        RUN.note("images", f"地图 {unit.id} 缓存命中")
        return
    best = None
    for k in range(2):
        RUN.note("images", f"画地图 {unit.id}（第 {k + 1} 次，{n} 关）")
        raw = await gen_image(prompt, kind="map")
        res = await respond_json(
            CHECK_MODEL, MAP_INSTR,
            [{"role": "user", "content": [{"type": "input_text", "text": f"应有 {n} 个台子。"}, image_input(raw)]}],
            kind="map-check",
            check=lambda r: [] if isinstance(r, dict) and isinstance(r.get("platforms"), list) else ["要 platforms"],
        )
        pts = [p for p in res.get("platforms") or [] if isinstance(p, list) and len(p) == 2]
        ok = len(pts) == n and all(8 <= p[1] <= 92 for p in pts)
        best = (raw, pts, res.get("chest")) if (best is None or ok) else best
        if ok:
            break
    raw, pts, chest = best
    if len(pts) != n:
        RUN.problem("images", f"{tb.id} 地图 {unit.id}：检测到 {len(pts)} 个台子，应有 {n} 个；坐标需人工核对")
        pts = (pts + [[15 + 70 * i / max(1, n - 1), 80 - 55 * i / max(1, n - 1)] for i in range(n)])[:n]
    (WORK / tb.id).mkdir(parents=True, exist_ok=True)
    (WORK / tb.id / f"map-{unit.id}.png").write_bytes(raw)
    to_webp(raw, img_abs)
    data = {"image": img_rel, "style": style}
    if state.get("intro"):
        data["intro"] = state["intro"]
    data["levels"] = [Flow(lesson=ls.id, x=round(float(p[0]), 1), y=round(float(p[1]), 1)) for ls, p in zip(unit.lessons, pts)]
    if isinstance(chest, list) and len(chest) == 2:
        data["chest"] = Flow(x=round(float(chest[0]), 1), y=round(float(chest[1]), 1))
    write_text(out, dump_yaml(data, f"{GEN_MARK}（tools/scenegen/images.py）：{tb.label()} {unit.number} {unit.title} 闯关地图"))
    state.update(key=key, theme=theme)
    write_json(theme_p, state)
    ov = [{"type": "bubble", "x": float(p[0]), "y": float(p[1]), "label": ls.number, "sub": ""} for ls, p in zip(unit.lessons, pts)]
    overlay(raw, ov, WORK / tb.id / "overlays" / f"map-{unit.id}.png")


async def run(tb, sel, *, force: bool = False, maps: bool = False, units=None) -> dict:
    res = await asyncio.gather(*(scene_for_lesson(tb, ls, force=force) for _, ls in sel), return_exceptions=True)
    done, failed = 0, 0
    for (_, ls), r in zip(sel, res):
        if isinstance(r, Exception):
            failed += 1
            RUN.problem("images", f"{ls.id}：{r!r}"[:400])
        elif r:
            done += 1
    if maps:
        seen = []
        for u, _ in sel:
            if u.id not in [x.id for x in seen]:
                seen.append(u)
        mres = await asyncio.gather(*(unit_map(tb, u, force=force) for u in seen), return_exceptions=True)
        for u, r in zip(seen, mres):
            if isinstance(r, Exception):
                RUN.problem("images", f"地图 {u.id}：{r!r}"[:400])
    return {"scenes": done, "failed": failed}
