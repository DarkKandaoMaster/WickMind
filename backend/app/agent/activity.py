"""游戏版场景课的活动（施工-游戏 §5 `POST /api/lesson/activity`）：直接出预制产物，不经模型。

产物和聊天里生成器出的产物同一格式（generators.base.Artifact），写进同一个上课会话（一条 content 为空串的 assistant 消息），
所以 lesson_state、学习事件、小结、工作区上下文都照常工作。产物 meta 另带 activity_id / lesson_id / textbook_id / auto，
learner/scene.py 据此算本课进度与星星。

各 kind：
  quiz       题库抽 count 题（QuizGenerator：按课分层 本课的题 → 通用题 → 同知识点别的课的题，没做过的优先；
             题库总数不够才调模型补——这是唯一可能调模型的情况）
  animation  活动写的 prebuilt，或 syllabus demos 里给本学段的第 demo 个（预制动画 / 算法演示追踪器）
  story      stories/<story>/story.json（+ p<k>.webp / p<k>.mp3）装订成 storybook 产物
  play       小游戏模板 + games/ 配置（agent/games.py 渲染；模块不在时出占位产物 meta.placeholder = true）；
             data.voice_lines = {台词原文: 预合成配音 URL}（intro / praise / hints 里查得到 mp3 的，前端朗读时直接播）
  code       labs 题库（CodelabGenerator；本知识点没有本学段能用的编程题（题目 profiles 过滤）→ fallback，不让模型现出）
  notes      不出产物，记一条 notes_done 事件
  material   学习资料面板里的一份：material = handout / slides / exercises（不写 = 第一份有预生成文件的）。
             预生成文件（materials/<教材>/<课>/，tools/scenegen/materials.py）直出 material 产物（同 create_material 的产物形状，
             下载走 GET /api/pack/<pack>/material/<教材>/<课>/<kind>?v=<版本>）；live = true → 现场调 create_material
             生成（版式同预生成：画风 / 封面插画 / 教材位置）。只打开预生成资料且文件不可用 → material_unavailable。
             教学视频（videos/index.yaml）只在场景接口里列出，前端直接播放，不出产物。
没有预制内容时返回 fallback = {reason: "no_prebuilt", ask}，artifact 为 None。
"""

from __future__ import annotations

import html as htmllib
import json
import logging
import time
import uuid

from sqlalchemy.orm import Session

from ..db.models import ChatSession, Message, _now
from ..learner import service as learner
from ..packs.loader import Lesson, Pack, Profile, SceneActivity, Textbook, Unit, _safe_rel
from . import generators
from .generators.base import BRIEF_LIMIT, Artifact, GenContext, theme_css, truncate, widget_config
from .generators.player import SCENE_STYLES, with_scene_style

log = logging.getLogger("wickmind.activity")

PLAY_MODALITY = "play"


class ActivityError(ValueError):
    """活动出不了（配置有问题等）；接口转成 4xx / 5xx。"""


def _fallback(act: SceneActivity) -> dict:
    return {"reason": "no_prebuilt", "ask": act.ask or None}


def find_existing(session: ChatSession, textbook_id: str, lesson_id: str, activity_id: str) -> dict | None:
    """会话里这一课这个活动最近出过的产物（完整 dict）；没有 None。"""
    for m in reversed(session.messages):
        for a in reversed(m.artifacts or []):
            meta = (a or {}).get("meta") or {}
            if (meta.get("activity_id") == activity_id and meta.get("lesson_id") == lesson_id
                    and meta.get("textbook_id") == textbook_id):
                return a
    return None


# ---------------------------------------------------------------- 各 kind
async def _animation(
    pack: Pack, profile: Profile, act: SceneActivity, ctx: GenContext, style: str | None = None,
) -> Artifact | None:
    from .orchestrator import prebuilt_artifact

    style = style or profile.scene_style
    if act.prebuilt:
        return prebuilt_artifact(pack, {"prebuilt": act.prebuilt, "title": act.title or None}, act.topic, style)
    demos = pack.demos_for(act.topic, profile.id)
    k = act.demo or 0
    if not 0 <= k < len(demos):
        return None
    d = demos[k]
    if d.prebuilt:
        return prebuilt_artifact(pack, {"prebuilt": d.prebuilt, "title": d.title}, act.topic, style)
    gen = generators.get("create_algo_demo")
    if gen is None or not d.algo:
        return None
    art = await gen.run({"topic_id": act.topic, "algo": d.algo, "params": dict(d.params or {}), "title": d.title}, ctx)
    if art.html:
        art.html = with_scene_style(art.html, style)
    art.meta.setdefault("modality", gen.modality)
    return art


def _restyled_animation(pack: Pack, profile: Profile, old: dict, style: str | None) -> dict:
    """复用动画时按当前模板和画风渲染，旧产物的配置与学习记录继续沿用。"""
    from .generators import algo_demo
    from .orchestrator import prebuilt_artifact

    style = style or profile.scene_style
    meta = old.get("meta") or {}
    if meta.get("generator") == "create_algo_demo" and style in SCENE_STYLES:
        cfg = widget_config(old.get("html"))
        if cfg and isinstance(cfg.get("algo"), str) and cfg["algo"] in algo_demo.ALGOS:
            return {**old, "html": with_scene_style(algo_demo.render_html(cfg, theme_css(profile)), style)}
    if meta.get("generator") != "prebuilt" or not meta.get("prebuilt"):
        return old
    try:
        art = prebuilt_artifact(pack, {"prebuilt": meta["prebuilt"], "title": old.get("title")}, meta.get("topic_id"), style)
    except Exception as e:  # noqa: BLE001
        log.info("预制动画 %s 重出失败，沿用旧产物：%s", meta.get("prebuilt"), e)
        return old
    return {**old, "html": art.html}


def story_artifact(pack: Pack, profile: Profile, story_id: str, topic_id: str | None) -> Artifact | None:
    """stories/<story_id>/story.json（storybook 生成器同 schema：title / pages[{text, heading?, image?, audio?}] / takeaway）
    → storybook 产物。页面里的 image / audio 是相对绘本目录的文件名（缺省找 p<k>.webp / p<k>.mp3），转成站内 URL。"""
    from .generators import storybook

    d = pack.story_dir(story_id)
    if d is None:
        return None
    try:
        raw = json.loads((d / "story.json").read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as e:
        log.warning("预生成绘本 %s 读不了：%s", story_id, e)
        return None
    rel_dir = f"stories/{story_id}"
    pages = []
    for k, p in enumerate(raw.get("pages") or [], start=1):
        if not isinstance(p, dict) or not str(p.get("text") or "").strip():
            continue

        def media(name: str | None, default: str) -> str | None:
            fname = name or default
            try:
                fname = _safe_rel(str(fname), "绘本素材")
            except ValueError:
                return None
            return pack.asset_url(f"{rel_dir}/{fname}") if (d / fname).is_file() else None

        img = media(p.get("image"), f"p{k}.webp")
        pages.append({
            "text": str(p["text"]).strip(), "heading": str(p.get("heading") or ""),
            "image": img, "placeholder": img is None, "audio": media(p.get("audio"), f"p{k}.mp3"),
        })
    if not pages:
        return None
    for k, p in enumerate(pages, start=1):
        if p["placeholder"]:  # 缺图的页用占位图（与 storybook 生成器一致）
            p["image"] = storybook.placeholder_png(p["heading"] or str(raw.get("title") or ""), k, len(pages), profile) or None
    cfg = {
        "title": str(raw.get("title") or "小绘本"), "pages": pages, "takeaway": str(raw.get("takeaway") or ""),
        "topicId": topic_id, "readAloud": "browser" if "voice" in profile.modalities else "",
    }
    return Artifact(
        kind="html", title=cfg["title"], html=storybook.render_html(cfg, theme_css(profile)),
        meta={
            "generator": "prebuilt-story", "modality": "storybook", "topic_id": topic_id, "story": story_id,
            "pages": len(pages), "images": sum(1 for p in pages if not p["placeholder"]),
            "audio": sum(1 for p in pages if p["audio"]), "brief": storybook.build_brief(cfg),
        },
    )


def _play_brief(template: str, cfg: dict) -> str:
    lines = [f"小游戏《{cfg.get('title') or template}》（玩法 {template}）"]
    if cfg.get("intro"):
        lines.append(f"规则：{cfg['intro']}")
    for key in ("items", "cards", "steps", "pairs", "samples"):
        if isinstance(cfg.get(key), list) and cfg[key]:
            lines.append(f"{key}：" + json.dumps(cfg[key], ensure_ascii=False)[:600])
            break
    return truncate("\n".join(lines), BRIEF_LIMIT)


def _placeholder_game(title: str, topic_id: str | None) -> str:
    """games 模块还没装上时的占位页：只有一个"完成"按钮（发 play_done 1 星），保证流程走得通。"""
    t = htmllib.escape(title)
    tid = json.dumps(topic_id or "")
    return (
        "<!doctype html><html lang=\"zh-CN\"><head><meta charset=\"utf-8\"><title>" + t + "</title>"
        "<style>html,body{margin:0;height:100%;font-family:system-ui,sans-serif}body{display:grid;place-items:center}"
        "button{font-size:20px;padding:12px 28px;border-radius:12px;border:0;background:#ffc93c}</style></head><body>"
        "<div style=\"text-align:center\"><h2>" + t + "</h2><p>小游戏还在制作中。</p>"
        "<button id=\"ok\">完成</button></div><script>document.getElementById('ok').onclick=function(){"
        "parent.postMessage({type:'WIDGET_EVENT',widget:'play',event:'play_done',stars:1,mistakes:0,time_ms:0,topicId:"
        + tid + "},'*')}</script></body></html>"
    )


def game_lines(cfg: dict) -> list[str]:
    """小游戏模板会念的配置台词（模板里 say(intro) / say(praise[i]) / say(hints[i]) 原样念；去首尾空白）。
    tools/scenegen/voice.py 按同一组字段预合成配音。模板自带的默认台词（配置没写时用）不在这里，现场合成。"""
    out: list[str] = []
    for t in [cfg.get("intro"), *(cfg.get("praise") or []), *(cfg.get("hints") or [])]:
        t = t.strip() if isinstance(t, str) else ""
        if t and t not in out:
            out.append(t)
    return out


def voice_lines(pack: Pack, profile: Profile, texts: list[str]) -> dict[str, str]:
    """{台词原文（去首尾空白）: 预合成配音 URL}，只收查得到 mp3 的（查法同场景台词：sha1 文件名 → voice/index.json 原文）。
    前端朗读桥（lib/narration.ts）收到 NARRATE 时按 text.trim() 查这张表，查到直接播、查不到走即时 TTS。"""
    from ..api.game import voice_url   # 懒导入：api.game 在模块级导入本模块

    out: dict[str, str] = {}
    for t in texts:
        url = voice_url(pack, profile, t)
        if url:
            out[t] = url
    return out


def play_voice_data(pack: Pack, profile: Profile, act: SceneActivity) -> dict | None:
    """play 产物的 data：{"voice_lines": {台词: URL}}；一句都没有预合成配音时 None。"""
    found = pack.game_config(act.topic or "", profile.id, act.game or "", act.config)
    if found is None:
        return None
    lines = voice_lines(pack, profile, game_lines(found[1]))
    return {"voice_lines": lines} if lines else None


def play_artifact(pack: Pack, profile: Profile, act: SceneActivity, style: str) -> Artifact | None:
    found = pack.game_config(act.topic or "", profile.id, act.game or "", act.config)
    if found is None:
        return None
    template, cfg = found
    cfg = {**cfg, "style": cfg.get("style") or style}
    title = str(cfg.get("title") or act.display_title())
    meta = {"generator": "game", "modality": PLAY_MODALITY, "topic_id": act.topic, "game": template, "game_id": act.game}
    try:
        from . import games as games_mod
    except ImportError:
        games_mod = None
    if games_mod is None:
        meta.update(placeholder=True, brief=f"小游戏《{title}》（还在制作中的占位页）")
        return Artifact(kind="html", title=title, html=_placeholder_game(title, act.topic), meta=meta)
    try:
        html = games_mod.render_game(template, cfg, "")
    except (ValueError, OSError) as e:
        raise ActivityError(f"小游戏 {template} 配置有问题：{e}") from e
    meta["brief"] = _play_brief(template, cfg)
    lines = voice_lines(pack, profile, game_lines(cfg))
    return Artifact(kind="html", title=title, html=html, meta=meta, data={"voice_lines": lines} if lines else None)


# ---------------------------------------------------------------- 学习资料
def material_meta_line(textbook: Textbook, unit: Unit, lesson: Lesson) -> str:
    """资料页脚 / 封面上的教材位置："浙教版 选必 4 · 第二章 … · 2.3 …"。"""
    return " · ".join(x for x in (
        textbook.label(), f"{unit.number} {unit.title}".strip(), f"{lesson.number} {lesson.title}".strip(),
    ) if x)


def material_url(pack: Pack, textbook_id: str, lesson_id: str, kind: str, version: str) -> str:
    return f"/api/pack/{pack.id}/material/{textbook_id}/{lesson_id}/{kind}?v={version}"


def material_artifact(pack: Pack, textbook: Textbook, lesson: Lesson, kind: str, topic_id: str | None, it: dict) -> Artifact:
    """把当前版本的预生成资料条目转成与 create_material 同形状的产物。"""
    from .generators.material import KINDS, build_brief

    fmt, format_name = KINDS[kind]
    data = {
        "kind": kind, "format": fmt, "format_name": str(it.get("format_name") or format_name),
        "url": material_url(pack, textbook.id, lesson.id, kind, it["version"]),
        "filename": str(it.get("filename") or f"{lesson.title}.{fmt}"),
        "subtitle": str(it.get("subtitle") or ""), "pages": it.get("pages"),
        "size_bytes": it["size_bytes"],
        "sections": [
            {"heading": str(x.get("heading") or ""), "bullets": [str(b) for b in x.get("bullets") or []], "notes": str(x.get("notes") or "")}
            for x in it.get("sections") or [] if isinstance(x, dict)
        ],
        "prebuilt": True,
    }
    title = str(it.get("title") or lesson.title)
    meta = {
        "generator": "prebuilt-material", "modality": "material", "topic_id": topic_id, "format": fmt, "kind": kind,
        "material": kind, "material_version": it["version"], "sections": len(data["sections"]),
        "brief": str(it.get("brief") or build_brief(data, title)),
    }
    return Artifact(id=uuid.uuid4().hex[:12], kind="material", title=title, data=data, meta=meta)


def _find_material(session: ChatSession, textbook_id: str, lesson_id: str, activity_id: str, kind: str, version: str) -> dict | None:
    """会话里这一课同版本的预生成资料产物。"""
    for m in reversed(session.messages):
        for a in reversed(m.artifacts or []):
            meta = (a or {}).get("meta") or {}
            if (meta.get("activity_id") == activity_id and meta.get("lesson_id") == lesson_id
                    and meta.get("textbook_id") == textbook_id and meta.get("material") == kind
                    and meta.get("material_version") == version):
                return a
    return None


async def _material(
    pack: Pack, profile: Profile, session: ChatSession, textbook: Textbook, unit: Unit, lesson: Lesson,
    act: SceneActivity, ctx: GenContext, *, style: str, kind: str | None, live: bool, cover: str | None,
) -> tuple[Artifact | None, dict | None]:
    """(产物, 复用的旧产物)。"""
    from .generators.material import KINDS
    from .quizbank import lesson_key

    ready = pack.lesson_materials(textbook.id, lesson.id) if kind is None or not live else {}
    if kind is None:
        kind = next((k for k in KINDS if k in ready), None)
        if kind is None:
            return None, None
    if kind not in KINDS:
        raise ActivityError(f"学习资料只有 {'/'.join(KINDS)}，没有 {kind}")
    if not live:
        item = ready.get(kind)
        if item is None:
            return None, None
        old = _find_material(session, textbook.id, lesson.id, act.id, kind, item["version"])
        if old is not None:
            return None, old
        return material_artifact(pack, textbook, lesson, kind, act.topic, item), None
    gen = generators.get("create_material")
    if gen is None:
        return None, None
    labels = {k: str(v.get("label") or "") for k, v in ((act.panel or {}).get("items") or {}).items() if isinstance(v, dict)}
    meta_line = material_meta_line(textbook, unit, lesson)
    t0 = time.time()
    art = await gen.run({
        "topic_id": act.topic, "_topic_ids": [t for t in lesson.topics if pack.has_topic(profile.id, t)],
        "kind": kind, "count": 8 if style == "kid" else 10,
        "title": f"{lesson.number} {lesson.title} {labels.get(kind) or KINDS[kind][1]}".strip()[:40],
        "_lesson": meta_line + (f"（教材第 {lesson.page} 页起）" if lesson.page else ""),
        "_lesson_key": lesson_key(textbook.id, lesson.id),
        "_look": {"style": style, "cover": cover, "meta": meta_line}, "_labels": labels,
    }, ctx)
    art.meta.update(material=kind, live=True, seconds=round(time.time() - t0, 1), modality="material")
    if isinstance(art.data, dict):
        art.data["live"] = True
    return art, None


# ---------------------------------------------------------------- 主入口
async def open_activity(
    db: Session,
    pack: Pack,
    session: ChatSession,
    textbook: Textbook,
    unit: Unit,
    lesson: Lesson,
    act: SceneActivity,
    *,
    style: str,
    new: bool = False,
    material: str | None = None,
    live: bool = False,
    cover: str | None = None,
) -> dict:
    """打开一个活动。返回 {artifact（完整 dict，接口再转公开版）| None, reused, message_id, fallback, event}。
    material / live / cover 只对 material 活动有用（哪一份、要不要现做、现做时的封面插画路径）。"""
    profile = pack.profile(session.profile_id)
    base = {"artifact": None, "reused": False, "message_id": None, "fallback": None, "event": None}
    stamp = {"activity_id": act.id, "lesson_id": lesson.id, "textbook_id": textbook.id, "unit_id": unit.id}

    if act.kind == "notes":
        ev, _m = learner.record_event(
            db, pack_id=pack.id, profile_id=profile.id, kind="notes_done", topic_id=act.topic,
            payload={**stamp, "cards": len(act.cards)}, session_id=session.id, user_id=session.user_id,
        )
        return {**base, "event": {"id": ev.id, "kind": ev.kind, "new_badges": getattr(ev, "new_badges", None) or []}}
    if act.kind == "material":
        ctx = GenContext(pack=pack, profile=profile, topic=pack.topic(act.topic), references="", session_id=session.id)
        art, old = await _material(pack, profile, session, textbook, unit, lesson, act, ctx,
                                   style=style, kind=material, live=live, cover=cover)
        if old is not None:
            return {**base, "artifact": old, "reused": True}
        if art is None:
            fallback = _fallback(act) if live else {"reason": "material_unavailable", "ask": None}
            return {**base, "fallback": fallback}
        return _save(db, session, art, stamp, act, base)

    if not new:
        old = find_existing(session, textbook.id, lesson.id, act.id)
        if old is not None:
            if act.kind == "play":  # 旧产物生成后才合成的配音也带上（只改返回的副本，不改库）
                vd = play_voice_data(pack, profile, act)
                if vd:
                    data = old.get("data") if isinstance(old.get("data"), dict) else {}
                    old = {**old, "data": {**data, **vd}}
            elif act.kind == "animation":
                old = _restyled_animation(pack, profile, old, style)
            return {**base, "artifact": old, "reused": True}

    ctx = GenContext(pack=pack, profile=profile, topic=pack.topic(act.topic), references="", session_id=session.id)
    art: Artifact | None
    if act.kind == "animation":
        art = await _animation(pack, profile, act, ctx, style)
    elif act.kind == "story":
        art = story_artifact(pack, profile, act.story or f"{act.topic}.{profile.id}", act.topic)
    elif act.kind == "play":
        art = play_artifact(pack, profile, act, style)
    elif act.kind == "quiz":
        gen = generators.get("create_quiz")
        from .quizbank import lesson_key

        # 按课出题：本课的题 → 通用题 → 同知识点别的课的题；题库（按学段过滤后）总数不够 count 才调模型
        art = await gen.run(
            {"topic_id": act.topic, "title": act.display_title(), "count": act.count or 3,
             "_lesson": lesson_key(textbook.id, lesson.id), "_bank_first": True}, ctx,
        )
        art.meta.setdefault("modality", gen.modality)
    elif act.kind == "code":
        from . import labbank

        if not labbank.load_labs(pack.dir, act.topic, profile.id):
            art = None
        else:
            gen = generators.get("create_codelab")
            art = await gen.run({"topic_id": act.topic, "title": act.display_title()}, ctx)
            art.meta.setdefault("modality", gen.modality)
    else:  # pragma: no cover —— kind 已由加载器校验
        raise ActivityError(f"不认识的活动类型 {act.kind}")
    if art is None:
        return {**base, "fallback": _fallback(act)}
    return _save(db, session, art, stamp, act, base)


def _save(db: Session, session: ChatSession, art: Artifact, stamp: dict, act: SceneActivity, base: dict) -> dict:
    """产物写进上课会话（一条 content 为空串的 assistant 消息）。"""
    art.meta.update(stamp)
    art.meta["auto"] = True
    art.meta.setdefault("topic_id", act.topic)
    full = art.to_dict()
    msg = Message(
        session_id=session.id,
        seq=(session.messages[-1].seq + 1) if session.messages else 0,
        role="assistant",
        content="",
        artifacts=[full],
    )
    db.add(msg)
    session.messages.append(msg)
    session.updated_at = _now()
    db.commit()
    return {**base, "artifact": full, "message_id": msg.id}
