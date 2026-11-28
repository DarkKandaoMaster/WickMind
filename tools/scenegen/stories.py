"""第 5 步 绘本：kid 学段每课一本（5 页），和 storybook 生成器同 schema，存 stories/<topic>.<profile>.<教材>-<课>/。

- 故事：gpt-6.2-astra + 后端绘本提示词（templates/generators/storybook.md），输入 = 本课教材页 + 本学段讲义 + 策划给的 story_brief；
  用 storybook.parse_config 解析。
- 插图：gpt-image-2.6-sunburst（1536×1024 medium，画风统一成游戏的 kid 画风）→ p<k>.webp（长边 1280，≤ 250 KB），并发 ≤ 4。
  插图只画场景与角色的动作、情绪：**不出现数字、点数、带数量的卡片、牌子 / 黑板 / 屏幕上的内容、文字**（故事正文讲到具体数字时，
  画面用排队、比高矮、举手之类不带数量的样子表达）。故事模型写的每页 scene / characters 先过 scene_problems，
  有数字 / 卡片 / 牌子之类的词就让 astra 改写 scene（最多 3 次），提示词里再加一段硬性禁令。
- 续跑：故事文字写好就存进 data/scenegen/<tb>/<lesson>/story.json（cfg）；插图有页失败时重跑只补缺的页。
  已完成的绘本是粘性缓存：story_brief 没变就不重做（提示词改了也不重做；要重做用 --force）。
- 配音：voice.ensure（gpt-audio-1.5 + 转写核对）→ 复制成 p<k>.mp3。
- 手写样板课（场景 yaml 没有 scenegen 标记，如第19课）里引用的绘本：重新生成到它引用的目录，旧目录先挪到 _待删除/。
"""

from __future__ import annotations

import asyncio
import json
import re
import shutil
import time

import yaml

import voice
from common import (
    PACK_DIR, PLANNER_MODEL, ROOT, RUN, Fatal, is_generated, is_low, lesson_pages, lesson_work, light_pack, read_json,
    respond, respond_json, sha, style_of, textbook_pages_text, to_webp, write_json,
)
from images import gen_image
from plan import load_plan

from app.agent import prompts  # noqa: E402
from app.agent.generators import storybook  # noqa: E402

VERSION = 2
PAGES = 5
PAGE_LIMIT = 80          # kid 每页正文字数上限（朗读约 15 s）
PAGE_LIMIT_LOW = 60      # 小学低年级（p1）
STORY_STYLE = ("warm, playful children's picture-book illustration, flat vector with soft gradients and gentle shading, "
               "rounded friendly shapes, bright harmonious palette (sunny yellow, sky blue, grass green, coral, cream)")
NO_NUMBERS = ("Show only the setting and what the characters are doing and feeling (poses, actions, facial expressions). "
              "Absolutely no numbers, digits, dots, dice faces, tally marks or counting marks; no cards, tags, signs, boards, "
              "screens, posters, papers or labels with anything on them; no text, letters or symbols anywhere. "
              "If order or quantity matters, show it only through the characters lining up, standing taller or shorter, "
              "raising hands, jumping or holding plain blank objects.")
SCENE_RULES = ("\n\n## 插图（scene 与 characters）\n"
               "- 每页 scene 只写场景和角色的动作、情绪（英文一句）：谁、在哪儿、在做什么、什么表情。\n"
               "- scene 和 characters 里**不要出现**任何数字、点数、数量词、卡片、牌子、黑板、屏幕、纸上的内容、文字、字母"
               "（画图模型会把它们画成和正文对不上的数字）。\n"
               "- 正文讲到具体数字时（比如 5、2、4、1），scene 用不带数量的画面表达：排成一队、比高矮、举手、跳起来、交换位置、"
               "抱着空白的盒子……\n"
               "- characters 里不要写带数字或文字的衣服、号码牌。")
_BAD_SCENE = re.compile(
    r"\d|\b(two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|twenty|hundred|dozen|numbers?|numbered|digits?|"
    r"numerals?|dots?|dotted|tally|tallies|labels?|labell?ed|text|letters?|written|writing|signs?|signboards?|charts?|graphs?|"
    r"scoreboards?|cards?|tags?|posters?|banners?|screens?|boards?|whiteboards?|blackboards?|chalkboards?|papers?|notes?|"
    r"jerseys? with|price)\b", re.I)


def scene_problems(cfg: dict) -> list[str]:
    out = []
    m = _BAD_SCENE.search(str(cfg.get("characters") or ""))
    if m:
        out.append(f"characters 里有「{m.group(0)}」")
    for k, p in enumerate(cfg.get("pages") or [], 1):
        m = _BAD_SCENE.search(str(p.get("scene") or ""))
        if m:
            out.append(f"第 {k} 页 scene 里有「{m.group(0)}」")
    return out


FIX_SCENE = ("你在改绘本插图的英文描述。把 characters 和每页 scene 改写成只描述场景、角色的动作和情绪，"
             "去掉所有数字、数量词、点数、卡片、牌子、黑板、屏幕、纸、文字、字母之类的东西；故事讲到数量或顺序时，"
             "改用排队、比高矮、举手、跳起来、交换位置等不带数量的画面。页数和每页的情节不变，角色外形不变（去掉号码之类）。"
             "只输出 JSON：{\"characters\": \"...\", \"scenes\": [\"第 1 页 scene\", ...]}")


async def clean_scenes(cfg: dict, lesson_id: str) -> dict:
    """scene / characters 里有数字、卡片、牌子之类的词就让 astra 改写（最多 3 次）；还不行就把数字删掉、记问题。"""
    probs = scene_problems(cfg)
    if not probs:
        return cfg
    RUN.note("stories", f"{lesson_id} 插图描述里有数字 / 卡片之类，改写", why="；".join(probs)[:200])
    n = len(cfg["pages"])

    def check(o):
        if not isinstance(o, dict) or not isinstance(o.get("scenes"), list) or len(o["scenes"]) != n:
            return [f"要 characters 和 {n} 条 scenes"]
        return scene_problems({"characters": o.get("characters", ""), "pages": [{"scene": x} for x in o["scenes"]]})

    src = {"characters": cfg.get("characters", ""), "scenes": [p.get("scene", "") for p in cfg["pages"]],
           "page_texts": [p.get("text", "") for p in cfg["pages"]]}
    try:
        res = await respond_json(PLANNER_MODEL, FIX_SCENE, json.dumps(src, ensure_ascii=False), kind="story-scene", check=check)
        cfg = {**cfg, "characters": res["characters"], "pages": [{**p, "scene": x} for p, x in zip(cfg["pages"], res["scenes"])]}
    except Fatal:
        raise
    except Exception as e:  # noqa: BLE001
        RUN.problem("stories", f"{lesson_id} 插图描述改写失败，只删掉数字：{e}"[:300])
        strip = lambda t: re.sub(r"\d+", "", str(t or ""))  # noqa: E731
        cfg = {**cfg, "characters": strip(cfg.get("characters")), "pages": [{**p, "scene": strip(p.get("scene"))} for p in cfg["pages"]]}
    return cfg


def image_prompt(cfg: dict, page: dict) -> str:
    return (f"{STORY_STYLE}. Characters: {cfg['characters']}. Scene: {page['scene']}. "
            f"Picture book page for young children, friendly and safe. {NO_NUMBERS}")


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
        RUN.mark(tb.id, lesson.id, "stories", "skip：teen 不做")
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
            RUN.mark(tb.id, lesson.id, "stories", "skip：策划里没有绘本")
            return None
        topic_id = act.get("topic") or pd["topics"][0]
        sid = story_id(topic_id, profile.id, tb.id, lesson.id)
        brief = act["story_brief"]
    else:
        RUN.mark(tb.id, lesson.id, "stories", "skip：没有策划结果" if lesson.topics else "skip：暂未收录")
        return None
    limit = PAGE_LIMIT_LOW if is_low(profile.id) else PAGE_LIMIT
    topic = pk.topic(topic_id)
    s, e = lesson_pages(lesson, unit)
    pages_text = textbook_pages_text(tb, s, e, limit=5000)
    instr = prompts.build("generators/storybook", {"pack": pk, "profile": profile, "has_voice": True})
    user = (f"请写一本绘本，共 {PAGES} 页。\n\n## 这一课\n{tb.label()} {lesson.number} {lesson.title}（{unit.number} {unit.title}）\n"
            f"知识点：{topic.title}——{topic.summary}\n\n## 故事构想\n{brief}\n\n## 本学段讲义\n"
            f"{pk.notes_markdown(topic_id, profile.id) or ''}\n\n## 教材这课的内容（知识以此为准）\n{pages_text}")
    who = "一到三年级的小朋友" if is_low(profile.id) else "五年级以下的孩子"
    length = (f"\n\n## 长度\n每页正文 2～4 个短句、不超过 {limit} 个字（要朗读给{who}听）；只讲这一课的内容，不扯到别的算法。"
              + ("句子要特别短，多用比喻和身边的事，不出现专业术语。" if is_low(profile.id) else ""))
    # 缓存键不含长度 / 插图规则（这两块改了不让旧绘本重画；长度不合格的旧绘本走 fit_pages 只改字）
    key = sha(VERSION, PLANNER_MODEL, instr, user)
    out_dir = PACK_DIR / "stories" / sid
    state_p = lesson_work(tb.id, lesson.id) / "story.json"
    state = read_json(state_p, {})
    sticky = state.get("done") and (out_dir / "story.json").is_file() and state.get("brief", brief) == brief
    if not force and (sticky or (state.get("key") == key and (out_dir / "story.json").is_file() and state.get("done"))):
        RUN.note("stories", f"{lesson.id} 缓存命中（{sid}）")
        data = read_json(out_dir / "story.json", {})
        if any(len(p.get("text", "")) > limit + 10 for p in data.get("pages") or []):
            data["pages"] = await fit_pages(data["pages"], lesson.id, limit)   # 只改字，插图不动
            (out_dir / "story.json").write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
        voice_ok = await _voice(out_dir, profile)
        RUN.mark(tb.id, lesson.id, "stories", f"cached（配音 {voice_ok} 页）")
        return {"story": sid, "cached": True, "audio": voice_ok}
    tmp_dir = lesson_work(tb.id, lesson.id) / "story-img"
    cfg = state.get("cfg") if (not force and state.get("key") == key and state.get("cfg")) else None
    if cfg:
        RUN.note("stories", f"{lesson.id} 续上次没画完的绘本（{sid}）")
    else:
        RUN.note("stories", f"{lesson.id} 写故事（{sid}）")
        for k in range(2):
            try:
                text = await respond(PLANNER_MODEL, instr, user + length + SCENE_RULES, kind="story")
                cfg = storybook.parse_config(text)
                if len(cfg["pages"]) < 4:
                    raise ValueError("页数不够")
                break
            except Fatal:
                raise
            except Exception as ex:  # noqa: BLE001
                cfg = None
                RUN.note("stories", f"{lesson.id} 故事解析失败，重写", why=str(ex)[:120])
        if cfg is None:
            raise RuntimeError("故事两次都没写成")
        cfg["pages"] = await fit_pages(cfg["pages"], lesson.id, limit)
        cfg = await clean_scenes(cfg, lesson.id)
        cfg["style"] = STORY_STYLE
        # 手写样板的旧目录先挪到 _待删除/
        if out_dir.exists() and hand and not state.get("done"):
            dst = ROOT / "_待删除" / f"stories-{sid}-{time.strftime('%Y%m%d-%H%M%S')}"
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(out_dir), str(dst))
            RUN.note("stories", f"旧绘本挪到 {dst.relative_to(ROOT)}")
        elif out_dir.exists() and any(out_dir.glob("p*.webp")):
            # 重写故事时旧插图不能留（页码对不上）：挪到 _待删除/
            dst = ROOT / "_待删除" / f"stories-{sid}-{time.strftime('%Y%m%d-%H%M%S')}"
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(out_dir), str(dst))
            RUN.note("stories", f"旧绘本挪到 {dst.relative_to(ROOT)}")
        write_json(state_p, {"key": key, "brief": brief, "story": sid, "done": False, "cfg": cfg})
    tmp_dir.mkdir(parents=True, exist_ok=True)

    async def img(k: int, page: dict) -> bool:
        dst = out_dir / f"p{k}.webp"
        if dst.is_file():
            return True
        try:
            raw = await gen_image(image_prompt(cfg, page), kind="story")
            (tmp_dir / f"p{k}.png").write_bytes(raw)
            to_webp(raw, dst, long_side=1280, max_kb=250)
            return True
        except Fatal:
            raise
        except Exception as ex:  # noqa: BLE001
            RUN.problem("stories", f"{tb.id}/{lesson.id} 第 {k} 页插图失败：{ex}"[:300])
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
    write_json(state_p, {"key": key, "brief": brief, "story": sid, "done": all(ok), "images": sum(ok), "audio": audio, "cfg": cfg})
    RUN.note("stories", f"{lesson.id} 绘本完成《{cfg['title']}》", pages=len(cfg["pages"]), images=sum(ok), audio=audio)
    RUN.mark(tb.id, lesson.id, "stories", f"ok（{sum(ok)}/{len(cfg['pages'])} 图，配音 {audio} 页）" if all(ok)
             else f"FAIL：插图 {sum(ok)}/{len(cfg['pages'])}，重跑补缺页")
    return {"story": sid, "pages": len(cfg["pages"]), "images": sum(ok), "audio": audio}


def fit_instr(limit: int) -> str:
    return (f"把绘本每一页的正文改短：每页 2～4 个短句、不超过 {limit} 个字；页数、页序、情节、角色名、知识点和数字都不变，"
            "删去和本页主线无关的枝节（尤其是扯到别的算法的内容）；口语、适合朗读。只输出 JSON：{\"pages\": [{\"heading\": ..., \"text\": ...}]}")


async def fit_pages(pages: list[dict], lesson_id: str, limit: int = PAGE_LIMIT) -> list[dict]:
    """有页超长就让 astra 压短（页数不变，插图对应关系不变）。"""
    PAGE = limit
    if all(len(p.get("text", "")) <= PAGE + 10 for p in pages):
        return pages
    RUN.note("stories", f"{lesson_id} 绘本页太长，压短")
    n = len(pages)

    def check(o):
        ps = o.get("pages") if isinstance(o, dict) else None
        if not isinstance(ps, list) or len(ps) != n:
            return [f"要 {n} 页"]
        return [f"第 {k} 页 {len(p.get('text', ''))} 字，超过 {PAGE}" for k, p in enumerate(ps, 1)
                if len(p.get("text", "")) > PAGE + 10]

    res = await respond_json(PLANNER_MODEL, fit_instr(PAGE), json.dumps({"pages": [{"heading": p.get("heading", ""), "text": p["text"]}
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
            RUN.problem("stories", f"{tb.id}/{ls.id}：{r!r}"[:400])
            RUN.mark(tb.id, ls.id, "stories", f"FAIL：{r!r}")
        elif r:
            out.append({"lesson": ls.id, **r})
    return {"stories": out}
