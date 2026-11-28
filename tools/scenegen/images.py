"""第 2 步 插画：场景图（+ 讲义卡片小插图、单元地图）→ webp → 看图校验热区。

- 场景图：gpt-image-2.6-sunburst，1536×1024，quality medium，提示词 = 画风前缀 + 本课主体 + 构图模板的物件位置；
  存 packs/k12-ai/scenes/<tb>/img/<lesson>.webp（≤ 400 KB）。并发 ≤ 4。
- 热区校验：gpt-6-luna 看图，返回每个物件写字面的实际框、各气泡候选点附近是否空旷；
  物件找不到 / 框落在禁区 / 能用的气泡点不够 → 重画一次；再不行记问题（坐标仍按模板）。
  物件找到了但位置和模板有偏差 → 用检测到的框（夹到合法范围）。
- 气泡位（layouts.pick_bubbles）：按优先级在空旷的候选点里挑，任意两个入口（含宝箱）按前端实际尺寸留间距、
  不压物件文字 / 热区、不压小灯、不钻到顶栏下面；不够就用不空旷的点（算不合格、重画），再不够少放一个非核心入口。
  看图结果存在 images.json 的 check 里，入口坐标每次运行都按现行规则重算（规则改了不用重画、不调接口）。
  叠加图（插画 + 1366×768 下入口的实际大小 + 物件文字区 + 宝箱 + 禁区）存 data/scenegen/<tb>/overlays/<lesson>.png 供人看。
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
    CHECK_MODEL, GEN_MARK, IMAGE_MODEL, IMAGE_QUALITY, PACK_DIR, RUN, WORK, Fatal, Flow, api, client, dump_yaml, image_input,
    is_generated, lesson_work, light_pack, read_json, respond_json, sha, style_of, to_webp, write_json, write_text,
)
from plan import load_plan

_img_sem = asyncio.Semaphore(4)
Y_MIN, Y_MAX = layouts.Y_MIN, layouts.Y_MAX
LAMP_X, LAMP_Y = 30.0, 65.0


async def gen_image(prompt: str, size: str = "1536x1024", kind: str = "image") -> bytes:
    async with _img_sem:
        t0 = time.time()
        r = await api(kind, client().images.generate, model=IMAGE_MODEL, prompt=prompt, size=size, quality=IMAGE_QUALITY, n=1)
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


def bubble_specs(plan: dict) -> list[dict]:
    """策划里放在气泡槽位的入口（按 b1～b4 顺序），带文字（teen 药丸宽度按文字算）和是否核心。"""
    from assemble import CORE

    out = []
    for a in sorted((a for a in plan["activities"] if str(a.get("slot", "")).startswith("b")), key=lambda a: a["slot"]):
        out.append({"slot": a["slot"], "label": a.get("label", ""), "sub": a.get("sub", ""), "kind": a["kind"],
                    "core": a["kind"] in CORE})
    return out


def evaluate(res: dict, layout_id: str, need_obj: list[str], bubbles: list[dict],
             obj_text: dict[str, tuple[str, str]] | None = None) -> dict:
    """看图结果 → 物件框（检测框夹到合法范围）+ 气泡位（layouts.pick_bubbles：互相留间距、不压物件文字 / 宝箱 / 小灯）。
    纯函数：不调接口，规则改了可以拿 images.json 里存的看图结果重算。返回 {ok, objects, bubbles: {slot: [x, y]}, dropped, notes}。"""
    lay = layouts.LAYOUTS[layout_id]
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
    empties = {int(b.get("i", -1)) for b in res.get("bubbles") or [] if isinstance(b, dict) and b.get("empty")}
    cands = [(p[0], p[1], i in empties) for i, p in enumerate(lay["bubbles"])]
    style = lay["style"]
    obj_text = obj_text or {}
    obj_entries = [{"type": "object", "x": b[0], "y": b[1], "w": b[2], "h": b[3], "skin": lay["objects"][sid]["skin"],
                    "label": obj_text.get(sid, ("看一看", ""))[0], "sub": obj_text.get(sid, ("", "八个字左右的小字"))[1]}
                   for sid, b in objs.items()]
    pick = layouts.pick_bubbles(cands, obj_entries, bubbles, style)
    if not pick["ok"]:
        ok = False
    notes += pick["notes"]
    txt = str(res.get("text_in_image") or "")
    if txt and not txt.startswith("无"):
        notes.append(f"画里有字：{txt[:60]}")
    return {"ok": ok, "objects": objs, "bubbles": pick["points"], "dropped": pick["dropped"], "notes": notes}


async def look(raw: bytes, layout_id: str) -> dict:
    """gpt-6-luna 看图：物件写字面的框、气泡候选点是否空旷、画里有没有字。"""
    return await respond_json(
        CHECK_MODEL, CHECK_INSTR,
        [{"role": "user", "content": [{"type": "input_text", "text": check_prompt(layout_id)}, image_input(raw)]}],
        kind="image-check", effort="low",
        check=lambda r: [] if isinstance(r, dict) and isinstance(r.get("objects"), dict) else ["要 objects"],
    )


def overlay(raw: bytes, entries: list[dict], out: Path, style: str | None = None) -> None:
    """插画 + 入口（1366×768 下的实际大小：kid 气泡圆、teen 药丸框、物件热区框与文字区）+ 宝箱 + 禁区（PNG，人审用）。"""
    from PIL import Image, ImageDraw, ImageFont

    im = Image.open(io.BytesIO(raw)).convert("RGB")
    W, H = im.size
    d = ImageDraw.Draw(im, "RGBA")
    font = None
    for f in ("/System/Library/Fonts/PingFang.ttc", "/System/Library/Fonts/STHeiti Medium.ttc",
              "/System/Library/Fonts/Hiragino Sans GB.ttc"):
        try:
            font = ImageFont.truetype(f, 22)
            break
        except OSError:
            continue
    sw, sh, _, crop = layouts._stage(1366, 768)
    kx, ky = W / sw, H / sh                     # 插画像素 / 1366 屏上的插画像素
    # 禁区：上下被 16:9 裁掉的部分、顶栏、小灯区
    d.rectangle([0, 0, W, H * Y_MIN / 100], fill=(255, 0, 0, 40))
    d.rectangle([0, H * 0.92, W, H], fill=(255, 0, 0, 40))
    d.rectangle([0, H * LAMP_Y / 100, W * LAMP_X / 100, H], fill=(255, 160, 0, 60))
    d.line([0, (crop + 70) * ky, W, (crop + 70) * ky], fill=(255, 0, 0, 160), width=2)   # 1366×768 顶栏下沿

    def shape(e):
        s_ = layouts._shape(e, style or "kid", 1366, 768)
        if s_[0] == "c":
            return "c", [(s_[1] - s_[3]) * kx, (s_[2] - s_[3]) * ky, (s_[1] + s_[3]) * kx, (s_[2] + s_[3]) * ky]
        return "r", [s_[1] * kx, s_[2] * ky, s_[3] * kx, s_[4] * ky]

    chest = None
    if style in layouts.CHEST:
        chest = {"type": "bubble", **layouts.CHEST[style], "chest": True}
    for e in entries + ([chest] if chest else []):
        x, y = e["x"] / 100 * W, e["y"] / 100 * H
        label = f"{e.get('label', '')} · {e.get('sub', '')}" if e.get("sub") else e.get("label", "")
        if e["type"] == "object":
            w, h = e["w"] / 100 * W, e["h"] / 100 * H
            d.rectangle([x, y, x + w, y + h], outline=(255, 40, 40, 255), width=4)
            if style:
                _k, tb = shape(e)
                d.rectangle(tb, outline=(255, 230, 0, 255), width=2)
            d.text((x + 6, y + 6), label, fill=(255, 255, 255, 255), font=font, stroke_width=3, stroke_fill=(0, 0, 0, 255))
            continue
        color = (255, 190, 0, 255) if e.get("chest") else (40, 120, 255, 255)
        if style:
            k, bb = shape(e)
            (d.ellipse if k == "c" else d.rounded_rectangle)(bb, outline=color, width=4, fill=(255, 255, 255, 70), **({} if k == "c" else {"radius": 20}))
        else:
            r = 0.055 * W
            d.ellipse([x - r, y - r * 0.8, x + r, y + r * 0.8], outline=color, width=4, fill=(255, 255, 255, 70))
        two = e.get("label", "") + ("\n" + e["sub"] if e.get("sub") else "")
        d.multiline_text((x, y), two, fill=(255, 255, 255, 255), font=font, anchor="mm", align="center",
                         stroke_width=3, stroke_fill=(0, 0, 0, 255))
    out.parent.mkdir(parents=True, exist_ok=True)
    im.save(out, "PNG")


def slot_entries(plan: dict, objs: dict, bubbles: dict, dropped: list[str] | None = None) -> dict[str, dict]:
    """槽位 → 入口坐标（object：左上角 + 宽高；bubble：中心）。dropped 里的气泡槽位不放（间距不够少放的非核心入口）。"""
    lay = layouts.LAYOUTS[plan["layout"]]
    out: dict[str, dict] = {}
    for sid, o in lay["objects"].items():
        box = objs.get(sid) or o["box"]
        out[sid] = {"type": "object", "x": box[0], "y": box[1], "w": box[2], "h": box[3], "skin": o["skin"]}
    for sid, p in (bubbles or {}).items():
        if sid in (dropped or []):
            continue
        out[sid] = {"type": "bubble", "x": float(p[0]), "y": float(p[1])}
    return out


def _chosen_check(state: dict) -> dict | None:
    """images.json 里被采用的那张图的看图结果（新格式存在 check；旧格式取第一个合格的 attempt，否则第一个）。"""
    if isinstance(state.get("check"), dict):
        return state["check"]
    atts = state.get("attempts") or []
    ok = [a for a in atts if a.get("ok")]
    pick = (ok or atts or [None])[0]
    return pick.get("raw") if pick else None


async def scene_for_lesson(tb, lesson, *, force: bool) -> dict | None:
    if not is_generated(PACK_DIR / "scenes" / tb.id / "lessons" / f"{lesson.id}.yaml"):
        RUN.mark(tb.id, lesson.id, "images", "skip：手写样板")
        return None
    pd = load_plan(tb.id, lesson.id)
    if not pd:
        RUN.mark(tb.id, lesson.id, "images", "skip：没有策划结果" if lesson.topics else "skip：暂未收录")
        return None
    plan = pd["plan"]
    prompt = layouts.scene_prompt(plan["layout"], plan["image_subject"])
    work = lesson_work(tb.id, lesson.id)
    state_p = work / "images.json"
    state = read_json(state_p, {})
    img_rel = f"img/{lesson.id}.webp"
    img_abs = PACK_DIR / "scenes" / tb.id / img_rel
    used_obj = sorted({a["slot"] for a in plan["activities"] if a["slot"].startswith("obj")})
    bspecs = bubble_specs(plan)
    n_bub = len(bspecs)
    obj_text = {a["slot"]: (a.get("label", ""), a.get("sub", "")) for a in plan["activities"] if a["slot"].startswith("obj")}
    key = sha(IMAGE_MODEL, IMAGE_QUALITY, prompt, used_obj, n_bub)
    status = "cached"
    if not force and state.get("key") == key and img_abs.is_file() and (work / "scene.png").is_file() and _chosen_check(state):
        RUN.note("images", f"{lesson.id} 场景图缓存命中")
    else:
        status = "ok"
        attempts = []
        best = None
        for k in range(2):
            RUN.note("images", f"{lesson.id} 画场景图（第 {k + 1} 次）", layout=plan["layout"])
            raw = await gen_image(prompt, kind="scene")
            (work).mkdir(parents=True, exist_ok=True)
            (work / f"scene-try{k + 1}.png").write_bytes(raw)
            res = await look(raw, plan["layout"])
            chk = evaluate(res, plan["layout"], used_obj, bspecs, obj_text)
            attempts.append({"ok": chk["ok"], "notes": chk["notes"], "raw": res})
            RUN.note("images", f"{lesson.id} 热区校验 {'通过' if chk['ok'] else '不合格'}", notes="；".join(chk["notes"]) or "-")
            if best is None or chk["ok"]:
                best = (raw, res)
            if chk["ok"]:
                break
        raw, res = best
        (work / "scene.png").write_bytes(raw)
        size = to_webp(raw, img_abs)
        state = {"key": key, "image": img_rel, "size": size, "kb": round(img_abs.stat().st_size / 1024),
                 "check": res, "attempts": attempts, "prompt": prompt, "cards": state.get("cards", {})}
    # 入口坐标每次都按现行规则从看图结果重算（不调接口）
    chk = evaluate(_chosen_check(state) or {}, plan["layout"], used_obj, bspecs, obj_text)
    if not chk["ok"]:
        RUN.problem("images", f"{tb.id}/{lesson.id} 场景图热区 / 气泡位不理想：{'；'.join(chk['notes'])}")
        status += "（热区不理想）"
    state.update(ok=chk["ok"], notes=chk["notes"], objects=chk["objects"], bubbles=chk["bubbles"], dropped=chk["dropped"])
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
        try:
            RUN.note("images", f"{lesson.id} 卡片 {j} 小插图")
            raw_c = await gen_image(cprompt, size="1024x1024", kind="card")
            to_webp(raw_c, absf, long_side=768, max_kb=120)
            card_imgs[str(j)] = {"key": ck, "image": rel}
        except Exception as e:  # noqa: BLE001 —— 卡片插图失败不影响场景（assemble 会去掉这张卡的 visual）
            if isinstance(e, Fatal):
                raise
            RUN.problem("images", f"{tb.id}/{lesson.id} 卡片 {j} 小插图失败：{e!r}"[:300])
    state["cards"] = card_imgs
    entries = slot_entries(plan, state.get("objects") or {}, state.get("bubbles") or {}, state.get("dropped"))
    ov = []
    for a in plan["activities"]:
        if a["slot"] not in entries:
            continue
        e = dict(entries[a["slot"]])
        e.update(label=a.get("label", ""), sub=a.get("sub", ""))
        ov.append(e)
    raw = (work / "scene.png").read_bytes()
    overlay(raw, ov, WORK / tb.id / "overlays" / f"{lesson.id}.png", style=pd["style"])
    state["entries"] = entries
    write_json(state_p, state)
    RUN.mark(tb.id, lesson.id, "images", status)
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
        state["theme"] = theme
        write_json(theme_p, state)          # 主题先存下（后面画图失败重跑时不用再想）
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
            RUN.problem("images", f"{tb.id}/{ls.id}：{r!r}"[:400])
            RUN.mark(tb.id, ls.id, "images", f"FAIL：{r!r}")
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
                RUN.problem("images", f"{tb.id} 地图 {u.id}：{r!r}"[:400])
    return {"scenes": done, "failed": failed}
