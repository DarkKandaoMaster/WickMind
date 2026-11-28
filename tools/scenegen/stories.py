"""第 5 步 绘本：kid 学段每课一本（5 页），和 storybook 生成器同 schema，存 stories/<topic>.<profile>.<教材>-<课>/。

- 故事：gpt-6.2-astra + 后端绘本提示词（templates/generators/storybook.md），输入 = 本课教材页 + 本学段讲义 + 策划给的 story_brief；
  用 storybook.parse_config 解析。
- 插图：gpt-image-2.6-sunburst（1536×1024 medium，画风统一成游戏的 kid 画风）→ p<k>.webp（长边 1280，≤ 250 KB），并发 ≤ 4。
- 配音：voice.ensure（gpt-audio-1.5 + 转写核对）→ 复制成 p<k>.mp3。
- 手写样板课（场景 yaml 没有 scenegen 标记，如第19课）里引用的绘本：重新生成到它引用的目录，旧目录先挪到 _待删除/。
"""

from __future__ import annotations

import asyncio
import json
import shutil
import time

import yaml

import voice
from common import (
    respond_json, PACK_DIR, PLANNER_MODEL, ROOT, RUN, is_generated, lesson_pages, lesson_work, light_pack, read_json, sha, style_of,
    textbook_pages_text, to_webp, write_json,
)
from images import gen_image
from plan import load_plan

from app.agent import prompts  # noqa: E402
from app.agent.generators import storybook  # noqa: E402

VERSION = 2
PAGES = 5
PAGE_LIMIT = 80          # kid 每页正文字数上限（朗读约 15 s）
STORY_STYLE = ("warm, playful children's picture-book illustration, flat vector with soft gradients and gentle shading, "
               "rounded friendly shapes, bright harmonious palette (sunny yellow, sky blue, grass green, coral, cream). "
               "Never show numbers, digits, dot patterns or tally marks that stand for quantities (cards and signs stay plain), "
               "because the picture must not contradict the numbers in the story text")


def _handwritten_story(tb, lesson) -> tuple[str, str] | None:
    """手写样板课里 story 活动引用的绘本目录与入口小字（sub）。"""
    p = PACK_DIR / "scenes" / tb.id / "lessons" / f"{lesson.id}.yaml"
    if is_generated(p):
        return None
    data = yaml.safe_load(p.read_text(encoding="utf-8")) or {}
    for a in data.get("activities") or []:
        if a.get("kind") == "story":
            first = lesson.topics[0] if lesson.topics else ""
            return a.get("story") or f"{a.get('topic') or first}.{tb.profile}", (a.get("entry") or {}).get("sub", "")
    return None


async def one(tb, unit, lesson, *, force: bool) -> dict | None:
    from assemble import story_id

    pk = light_pack()
    profile = pk.profile(tb.profile)
    if style_of(profile) != "kid" or "storybook" not in profile.modalities:
        return None
    hand = _handwritten_story(tb, lesson)
    pd = load_plan(tb.id, lesson.id)
    if hand:
        sid, sub = hand
        brief = f"这本绘本叫「{sub}」主题（场景课入口上写着它）。"
        # 原手写简版（第一次重生成时已挪到 _待删除/stories-<id>-<时间>/；取最早那份，保证缓存键稳定）
        backups = sorted((ROOT / "_待删除").glob(f"stories-{sid}-*/story.json"))
        old = read_json(backups[0] if backups else PACK_DIR / "stories" / sid / "story.json", {})
        if old:
            brief += f"原来的简版绘本：{json.dumps(old, ensure_ascii=False)}；保留它的情境和角色，写得更完整。"
        topic_id = lesson.topics[0]
    elif pd:
        act = next((a for a in pd["plan"]["activities"] if a["kind"] == "story"), None)
        if not act:
            return None
        topic_id = act.get("topic") or pd["topics"][0]
        sid = story_id(topic_id, profile.id, tb.id, lesson.id)
        brief = act["story_brief"]
    else:
        return None
    topic = pk.topic(topic_id)
    s, e = lesson_pages(lesson, unit)
    pages_text = textbook_pages_text(tb, s, e, limit=5000)
    instr = prompts.build("generators/storybook", {"pack": pk, "profile": profile, "has_voice": True})
    user = (f"请写一本绘本，共 {PAGES} 页。\n\n## 这一课\n{tb.label()} {lesson.number} {lesson.title}（{unit.number} {unit.title}）\n"
            f"知识点：{topic.title}——{topic.summary}\n\n## 故事构想\n{brief}\n\n## 本学段讲义\n"
            f"{pk.notes_markdown(topic_id, profile.id) or ''}\n\n## 教材这课的内容（知识以此为准）\n{pages_text}")
    length = (f"\n\n## 长度\n每页正文 2～4 个短句、不超过 {PAGE_LIMIT} 个字（要朗读给五年级以下的孩子听）；只讲这一课的内容，不扯到别的算法。")
    # 缓存键不含长度要求（长度不合格的旧绘本走 fit_pages 只改字，不重画插图）
    key = sha(VERSION, PLANNER_MODEL, instr, user)
    out_dir = PACK_DIR / "stories" / sid
    state_p = lesson_work(tb.id, lesson.id) / "story.json"
    state = read_json(state_p, {})
    if not force and state.get("key") == key and (out_dir / "story.json").is_file() and state.get("done"):
        RUN.note("stories", f"{lesson.id} 缓存命中（{sid}）")
        data = read_json(out_dir / "story.json", {})
        if any(len(p.get("text", "")) > PAGE_LIMIT + 10 for p in data.get("pages") or []):
            data["pages"] = await fit_pages(data["pages"], lesson.id)   # 只改字，插图不动
            (out_dir / "story.json").write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
        voice_ok = await _voice(out_dir, profile)
        return {"story": sid, "cached": True, "audio": voice_ok}
    RUN.note("stories", f"{lesson.id} 写故事（{sid}）")
    cfg = None
    for k in range(2):
        try:
            from common import respond

            text = await respond(PLANNER_MODEL, instr, user + length, kind="story")
            cfg = storybook.parse_config(text)
            if len(cfg["pages"]) < 4:
                raise ValueError("页数不够")
            break
        except Exception as ex:  # noqa: BLE001
            RUN.note("stories", f"{lesson.id} 故事解析失败，重写", why=str(ex)[:120])
    if cfg is None:
        raise RuntimeError("故事两次都没写成")
    cfg["pages"] = await fit_pages(cfg["pages"], lesson.id)
    cfg["style"] = STORY_STYLE
    # 手写样板的旧目录先挪到 _待删除/
    if out_dir.exists() and hand and not state.get("done"):
        dst = ROOT / "_待删除" / f"stories-{sid}-{time.strftime('%Y%m%d-%H%M%S')}"
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(out_dir), str(dst))
        RUN.note("stories", f"旧绘本挪到 {dst.relative_to(ROOT)}")
    tmp_dir = lesson_work(tb.id, lesson.id) / "story-img"
    tmp_dir.mkdir(parents=True, exist_ok=True)

    async def img(k: int, page: dict) -> bool:
        try:
            raw = await gen_image(storybook.image_prompt(cfg, page), kind="story")
            (tmp_dir / f"p{k}.png").write_bytes(raw)
            to_webp(raw, out_dir / f"p{k}.webp", long_side=1280, max_kb=250)
            return True
        except Exception as ex:  # noqa: BLE001
            RUN.problem("stories", f"{lesson.id} 第 {k} 页插图失败：{ex}"[:300])
            return False

    out_dir.mkdir(parents=True, exist_ok=True)
    ok = await asyncio.gather(*(img(k, p) for k, p in enumerate(cfg["pages"], 1)))
    story = {
        "title": cfg["title"],
        "pages": [{"heading": p.get("heading", ""), "text": p["text"], "image": f"p{k}.webp"}
                  for k, p in enumerate(cfg["pages"], 1)],
        "takeaway": cfg.get("takeaway", ""),
        "_meta": {"by": "tools/scenegen/stories.py", "lesson": f"{tb.id}/{lesson.id}", "characters": cfg.get("characters"),
                  "scenes": [p.get("scene") for p in cfg["pages"]]},
    }
    (out_dir / "story.json").write_text(json.dumps(story, ensure_ascii=False, indent=1), encoding="utf-8")
    audio = await _voice(out_dir, profile)
    write_json(state_p, {"key": key, "story": sid, "done": all(ok), "images": sum(ok), "audio": audio})
    RUN.note("stories", f"{lesson.id} 绘本完成《{cfg['title']}》", pages=len(cfg["pages"]), images=sum(ok), audio=audio)
    return {"story": sid, "pages": len(cfg["pages"]), "images": sum(ok), "audio": audio}


FIT_INSTR = (f"把绘本每一页的正文改短：每页 2～4 个短句、不超过 {PAGE_LIMIT} 个字；页数、页序、情节、角色名、知识点和数字都不变，"
             "删去和本页主线无关的枝节（尤其是扯到别的算法的内容）；口语、适合朗读。只输出 JSON：{\"pages\": [{\"heading\": ..., \"text\": ...}]}")


async def fit_pages(pages: list[dict], lesson_id: str) -> list[dict]:
    """有页超长就让 astra 压短（页数不变，插图对应关系不变）。"""
    if all(len(p.get("text", "")) <= PAGE_LIMIT + 10 for p in pages):
        return pages
    RUN.note("stories", f"{lesson_id} 绘本页太长，压短")
    n = len(pages)

    def check(o):
        ps = o.get("pages") if isinstance(o, dict) else None
        if not isinstance(ps, list) or len(ps) != n:
            return [f"要 {n} 页"]
        return [f"第 {k} 页 {len(p.get('text', ''))} 字，超过 {PAGE_LIMIT}" for k, p in enumerate(ps, 1)
                if len(p.get("text", "")) > PAGE_LIMIT + 10]

    res = await respond_json(PLANNER_MODEL, FIT_INSTR, json.dumps({"pages": [{"heading": p.get("heading", ""), "text": p["text"]}
                                                                           for p in pages]}, ensure_ascii=False),
                             kind="story-fit", check=check)
    out = []
    for p, q in zip(pages, res["pages"]):
        out.append({**p, "heading": storybook._plain(q.get("heading") or p.get("heading", ""))[:12],
                    "text": storybook._plain(q["text"])})
    return out


async def _voice(out_dir, profile) -> int:
    data = read_json(out_dir / "story.json", {})
    pages = data.get("pages") or []
    res = await asyncio.gather(*(voice.ensure(p.get("text", ""), profile) for p in pages), return_exceptions=True)
    n = 0
    for k, r in enumerate(res, 1):
        if isinstance(r, dict) and r.get("path"):
            dst = out_dir / f"p{k}.mp3"
            if not dst.is_file() or dst.read_bytes() != r["path"].read_bytes():
                shutil.copyfile(r["path"], dst)
            n += 1
    return n


async def run(tb, sel, *, force: bool = False) -> dict:
    res = await asyncio.gather(*(one(tb, u, ls, force=force) for u, ls in sel), return_exceptions=True)
    out = []
    for (_, ls), r in zip(sel, res):
        if isinstance(r, Exception):
            RUN.problem("stories", f"{ls.id}：{r!r}"[:400])
        elif r:
            out.append({"lesson": ls.id, **r})
    return {"stories": out}
