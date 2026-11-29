"""落盘：策划草稿 + 插画校验结果 + 通过检查的小游戏 + 已生成的绘本 → scenes/<tb>/lessons/<lesson>.yaml；最后 load_pack 校验。

- 手写样板（第一行没有 GEN_MARK）不覆盖。
- 没通过自动通关的小游戏、还没生成的绘本、没画出来的卡片插图：对应活动 / visual 不写（yaml 永远和已有素材一致）。
- 写完一批立刻 load_pack；不通过就整批先撤回，再一课一课重新写入、每课 load_pack，只把出问题的那几课挪回草稿区
  （data/scenegen/<tb>/rejected/），别的课照常落盘，课程包始终能加载。
- check：load_pack + 每课 Pack.scene()，再按前端实际尺寸查入口间距（layouts.scene_entry_problems，手写样板也查）。
- 写代码（code）：teen 场景、策划里没放 code、本课某个知识点有本学段能用的编程题（packs/k12-ai/labs/，Pack.has_labs）时，
  落盘时自动补一个"写代码"气泡（非核心）：已有入口位置不动，按构图的气泡候选点（看图判定空旷的优先）找一个和
  所有入口 / 宝箱 / 小灯 / 顶栏都不冲突的点（layouts.bubble_problems）；找不到就不放并记一条说明。插画不重画、不调接口。
"""

from __future__ import annotations

import shutil
import time

from common import (
    GEN_MARK, PACK_DIR, PACK_ID, RUN, WORK, Flow, FlowList, dump_yaml, is_generated, lesson_work, light_pack, pack,
    read_json, write_text,
)
from plan import ACT_ID, load_plan

CORE = {"notes", "animation", "play", "quiz"}
ICON = {"notes": "board", "animation": "play", "play": "puzzle", "story": "book", "quiz": "question", "code": "code"}


def story_id(topic: str, profile: str, tb_id: str, lesson_id: str) -> str:
    return f"{topic}.{profile}.{tb_id}-{lesson_id}"


def game_id(tb_id: str, lesson_id: str) -> str:
    return f"{tb_id}-{lesson_id}"


def scene_yaml(tb, lesson, pd: dict, img: dict) -> tuple[dict, list[str]]:
    plan = pd["plan"]
    notes: list[str] = []
    first = pd["topics"][0]
    entries = img["entries"]
    data: dict = {"image": img["image"], "style": pd["style"]}
    for k in ("intro", "why_hint", "summary"):
        data[k] = plan[k].strip()
    data["sticker"] = Flow(id=plan["sticker"]["id"], title=plan["sticker"]["title"])
    acts = []
    for a in plan["activities"]:
        kind = a["kind"]
        aid = ACT_ID[kind]
        topic = a.get("topic") or first
        e = entries.get(a["slot"])
        if e is None:
            notes.append(f"{a.get('label', kind)}（{a['slot']}）：气泡位不够，这个非核心入口不放")
            continue
        if e["type"] == "object":
            entry = Flow(type="object", x=e["x"], y=e["y"], w=e["w"], h=e["h"], skin=e["skin"], label=a["label"], sub=a["sub"])
        else:
            # 写代码入口一律用统一文案（策划自拟的文案可能和实际出的编程题对不上）
            label, sub = (CODE_LABEL, CODE_SUB) if kind == "code" else (a["label"], a["sub"])
            entry = Flow(type="bubble", x=e["x"], y=e["y"], icon=ICON[kind], label=label, sub=sub)
        act: dict = {"id": aid, "kind": kind}
        if topic != first:
            act["topic"] = topic
        if kind in CORE:
            act["core"] = True
        if kind == "notes":
            cards = []
            for j, c in enumerate(a.get("cards") or [], 1):
                card: dict = {"title": c["title"], "text": c["text"]}
                v = c.get("visual")
                if isinstance(v, dict):
                    if v.get("kind") == "image":
                        ci = (img.get("cards") or {}).get(str(j))
                        if ci and (PACK_DIR / "scenes" / tb.id / ci["image"]).is_file():
                            card["visual"] = Flow(kind="image", src=ci["image"])
                        else:
                            notes.append(f"卡片 {j} 的插图没画出来，visual 去掉")
                    else:
                        card["visual"] = Flow(kind=v["kind"], values=FlowList(v["values"]))
                if c.get("say"):
                    card["say"] = c["say"]
                cards.append(card)
            act["entry"] = entry
            act["cards"] = cards
        elif kind == "play":
            g = read_json(lesson_work(tb.id, lesson.id) / "game.json", {})
            gid = game_id(tb.id, lesson.id)
            f = PACK_DIR / "games" / f"{topic}.{pd['profile']}.{gid}.yaml"
            if not (g.get("ok") and f.is_file()):
                notes.append("小游戏没通过自动通关检查（或还没跑 games），玩一玩入口先不放")
                continue
            act["game"] = gid
            act["entry"] = entry
        elif kind == "story":
            sid = story_id(topic, pd["profile"], tb.id, lesson.id)
            if not (PACK_DIR / "stories" / sid / "story.json").is_file():
                notes.append("绘本还没生成，听故事入口先不放")
                continue
            act["story"] = sid
            act["entry"] = entry
        elif kind == "quiz":
            act["count"] = int(a.get("count") or 3)
            act["entry"] = entry
        else:
            act["entry"] = entry
        # entry 放在 id / kind / core 后面、内容前面，读起来顺
        ordered = {k: act[k] for k in ("id", "kind", "topic", "core", "game", "story", "count", "entry") if k in act}
        ordered.update({k: v for k, v in act.items() if k not in ordered})
        acts.append(ordered)
    code_act, why = code_activity(pd, img, entries, acts, first)
    if code_act is not None:
        acts.append(code_act)
    elif why:
        notes.append(why)
    data["activities"] = acts
    return data, notes


def _code_text() -> tuple[str, str]:
    """"写代码"入口的统一文案：取通用场景 scenes/_defaults.yaml（teen）里 code 活动的 label / sub，全站一处来源。"""
    import yaml

    d = yaml.safe_load((PACK_DIR / "scenes" / "_defaults.yaml").read_text(encoding="utf-8"))
    e = next(a["entry"] for a in d["teen"]["activities"] if a.get("kind") == "code")
    return e["label"], e["sub"]


CODE_LABEL, CODE_SUB = _code_text()


def code_activity(pd: dict, img: dict, entries: dict, acts: list[dict], first: str) -> tuple[dict | None, str | None]:
    """teen 场景自动补"写代码"气泡（见模块说明）。返回 (活动, None) / (None, 不放的原因) / (None, None = 不该放)。"""
    if pd.get("style") != "teen" or any(a.get("kind") == "code" for a in acts):
        return None, None
    pk = light_pack()
    topic = next((t for t in pd["topics"] if pk.has_labs(t, pd["profile"])), None)
    if topic is None:
        return None, None
    import layouts
    from images import _chosen_check

    style = "teen"
    lay = layouts.LAYOUTS[pd["plan"]["layout"]]
    placed = []
    for a in acts:
        e = dict(a["entry"])
        placed.append(e)
    objs = [e for e in placed if e.get("type") == "object"]
    bubs = [e for e in placed if e.get("type") != "object"]
    others = layouts._obstacles(objs, style) + [(f"气泡「{b.get('label', '')}」", b) for b in bubs]  # noqa: SLF001
    chk = _chosen_check(img) or {}
    empties = {int(b.get("i", -1)) for b in chk.get("bubbles") or [] if isinstance(b, dict) and b.get("empty")}
    cands = list(enumerate(lay["bubbles"]))
    order = [c for c in cands if c[0] in empties] + [c for c in cands if c[0] not in empties]
    for _i, (x, y) in order:
        e = {"type": "bubble", "label": CODE_LABEL, "sub": CODE_SUB, "x": float(x), "y": float(y)}
        e["y"] = max(e["y"], layouts.min_center_y(e, style))
        if layouts.bubble_problems(e, others, style):
            continue
        entry = Flow(type="bubble", x=round(e["x"], 1), y=round(e["y"], 1), icon=ICON["code"], label=CODE_LABEL, sub=CODE_SUB)
        act: dict = {"id": ACT_ID["code"], "kind": "code"}
        if topic != first:
            act["topic"] = topic
        act["entry"] = entry
        return act, None
    return None, f"写代码（{topic} 有编程题）：没有不冲突的气泡位，入口先不放"


def _header(tb, lesson, pd: dict, img: dict) -> str:
    return (
        f"{GEN_MARK}（tools/scenegen，{time.strftime('%Y-%m-%d %H:%M')}）：{tb.label()} {lesson.number} {lesson.title}\n"
        f"# 场景：{pd['plan'].get('scene', '')}\n"
        f"# 构图 {pd['plan']['layout']}；热区校验 {'通过' if img.get('ok') else '未通过：' + '；'.join(img.get('notes') or [])}\n"
        "# 要手改就删掉第一行的 scenegen 标记（之后流水线不再覆盖这个文件）。"
    )


def _restore(out, old, rej) -> None:
    rej.mkdir(parents=True, exist_ok=True)
    shutil.copy2(out, rej / out.name)
    if old is None:
        shutil.move(str(out), str(rej / (out.name + ".moved")))
    else:
        write_text(out, old)


async def run(tb, sel) -> dict:
    written, skipped = [], []
    pending: dict = {}          # out → (lesson_id, 新内容, 旧内容)
    for _, ls in sel:
        out = PACK_DIR / "scenes" / tb.id / "lessons" / f"{ls.id}.yaml"
        if not is_generated(out):
            skipped.append(ls.id)
            RUN.mark(tb.id, ls.id, "write", "skip：手写样板")
            continue
        pd = load_plan(tb.id, ls.id)
        img = read_json(lesson_work(tb.id, ls.id) / "images.json", {})
        if not pd or not img.get("entries") or not (PACK_DIR / "scenes" / tb.id / img.get("image", "-")).is_file():
            if ls.topics:
                RUN.mark(tb.id, ls.id, "write", "skip：缺策划或场景图（用通用场景）")
            continue
        try:
            data, notes = scene_yaml(tb, ls, pd, img)
        except Exception as e:  # noqa: BLE001
            RUN.problem("write", f"{tb.id}/{ls.id} 拼场景 yaml 失败：{e!r}"[:400])
            RUN.mark(tb.id, ls.id, "write", f"FAIL：{e!r}")
            continue
        for n in notes:
            RUN.note("write", f"{ls.id}：{n}")
        text = dump_yaml(data, _header(tb, ls, pd, img))
        prev = out.read_text(encoding="utf-8") if out.exists() else None
        if prev is not None and prev.split("\n", 1)[1:] == text.split("\n", 1)[1:]:
            RUN.mark(tb.id, ls.id, "write", "ok（没有变化）")      # 只差第一行的时间戳：不重写，免得 git 里来回变
            continue
        pending[out] = (ls.id, text, prev)
    if not pending:
        return {"written": written, "skipped_handwritten": skipped}
    for out, (_lid, text, _old) in pending.items():
        write_text(out, text)
    rej = WORK / tb.id / "rejected"
    try:
        pack(fresh=True)
        written = [lid for lid, _t, _o in pending.values()]
        RUN.note("write", f"写了 {len(written)} 课场景 yaml，load_pack 通过", lessons=",".join(written))
    except Exception as e:  # noqa: BLE001
        RUN.note("write", f"整批 load_pack 不通过，逐课重试：{str(e)[:300]}")
        # 先整批撤回：原来就有的文件写回旧内容，原来没有的挪到草稿区暂存（不删文件）
        for out, (_lid, _t, old) in pending.items():
            if old is not None:
                write_text(out, old)
            elif out.exists():
                rej.mkdir(parents=True, exist_ok=True)
                shutil.move(str(out), str(rej / (out.name + ".hold")))
        try:
            pack(fresh=True)
        except Exception as e0:  # noqa: BLE001
            RUN.problem("write", f"撤回本批后 load_pack 仍不通过（问题不在这批场景 yaml）：{e0}"[:1500])
            return {"written": [], "skipped_handwritten": skipped, "load_pack": "broken"}
        for out, (lid, text, old) in pending.items():
            write_text(out, text)
            try:
                pack(fresh=True)
                written.append(lid)
            except Exception as e1:  # noqa: BLE001
                RUN.problem("write", f"{tb.id}/{lid} 场景 yaml 让 load_pack 不通过，挪回草稿区：{e1}"[:1500])
                RUN.mark(tb.id, lid, "write", "FAIL：load_pack 不通过（见问题清单）")
                _restore(out, old, rej)
        RUN.note("write", f"逐课写入：{len(written)} 课通过", lessons=",".join(written))
    for out, (lid, _t, _o) in pending.items():
        if lid in written:
            RUN.mark(tb.id, lid, "write", "ok")
    return {"written": written, "skipped_handwritten": skipped}


async def check(tb, sel) -> dict:
    """load_pack + 每课 Pack.scene() 解析一遍，列出活动。"""
    try:
        pk = pack(fresh=True)
    except Exception as e:  # noqa: BLE001
        RUN.problem("check", f"load_pack 失败：{e}"[:2000])
        return {"ok": False}
    import layouts

    summary = {}
    for _, ls in sel:
        sc = pk.scene(tb.id, ls.id)
        if sc is None:
            RUN.problem("check", f"{tb.id}/{ls.id} 没有场景")
            continue
        summary[ls.id] = {"default": sc.default, "activities": [f"{a.id}:{a.kind}" for a in sc.activities]}
        RUN.note("check", f"{ls.id} {'通用场景' if sc.default else '专属场景'}", acts=" ".join(summary[ls.id]["activities"]))
        if not sc.default:
            ents = [a.entry.model_dump() if hasattr(a.entry, "model_dump") else dict(a.entry) for a in sc.activities
                    if getattr(a.entry, "type", None) != "dock"]   # dock（学习资料）在顶栏，不占插画
            probs = layouts.scene_entry_problems(ents, sc.style or "kid")
            for p in probs:
                RUN.problem("check", f"{tb.id}/{ls.id} 入口间距：{p}")
            summary[ls.id]["spacing"] = probs
    return {"ok": True, "pack": PACK_ID, "lessons": summary}
