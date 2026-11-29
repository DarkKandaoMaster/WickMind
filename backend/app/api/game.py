"""游戏版接口（施工-游戏 §5，返回形状见施工说明 §5「实现备注」）：

免登录（GET /api/pack* 已在 auth.is_public_path 放行）：
  GET  /api/pack/{pack}/textbooks/{tb}/units/{unit}/map       单元闯关地图
  GET  /api/pack/{pack}/textbooks/{tb}/lessons/{lesson}/scene 场景课配置（台词带 voice_url）
  GET  /api/pack/{pack}/asset/{path}                          插画 / 绘本页 / 音频（scenes/ stories/ games/ 下）
  GET  /api/pack/{pack}/voice/{sha1}.mp3                      预合成配音
  GET  /api/pack/{pack}/material/{tb}/{lesson}/{kind}          预生成学习资料（讲义 / 课件 / 习题）下载，文件名 = 课名 + 资料名
  （教学视频 / 封面走 asset：/api/pack/{pack}/asset/videos/<file>，FileResponse 支持 Range，可以拖进度条）
要登录：
  POST /api/lesson/activity                                   打开一个活动：直接出预制产物写进上课会话
  GET  /api/lesson/progress?textbook_id=&lesson_id=           本课进度（SceneProgress）
"""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import FileResponse
from pydantic import BaseModel
from sqlalchemy.orm import Session

from ..agent import activity as activities
from ..agent.generators.base import public_artifact
from ..auth.service import require_user
from ..db.base import get_db
from ..db.models import ChatSession, User
from ..learner import lesson as lessons
from ..learner import scene as scene_progress
from ..packs.loader import Pack, Profile, Scene, Textbook, get_pack
from ..speech import tts

router = APIRouter(prefix="/api")

_CACHE = {"Cache-Control": "public, max-age=86400"}
_MEDIA_TYPES = {".webp": "image/webp", ".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg",
                ".svg": "image/svg+xml", ".mp3": "audio/mpeg", ".mp4": "video/mp4"}
_DOC_TYPES = {"docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
              "pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation"}


def _pack_or_404(pack_id: str) -> Pack:
    try:
        return get_pack(pack_id)
    except FileNotFoundError:
        raise HTTPException(404, f"没有课程包 {pack_id}")
    except Exception as e:  # noqa: BLE001
        raise HTTPException(500, f"课程包 {pack_id} 加载失败：{type(e).__name__}: {e}")


def _textbook_or_404(pack: Pack, textbook_id: str) -> Textbook:
    tb = pack.textbook(textbook_id)
    if tb is None:
        raise HTTPException(404, f"课程包 {pack.id} 没有教材 {textbook_id}")
    return tb


# ---------------------------------------------------------------- 台词与配音
def voice_url(pack: Pack, profile: Profile | None, text: str | None) -> str | None:
    """台词的预合成配音 URL：先按 sha1(voice + instructions + text) 找 voice/<sha1>.mp3，再按 voice/index.json 的原文找。"""
    t = (text or "").strip()
    if not t:
        return None
    key = tts.voice_key(t, profile)
    p = pack.voice_path(key)
    if p is None or not p.is_file():
        key = pack.voice_by_text(t)
        if key is None:
            return None
    return f"/api/pack/{pack.id}/voice/{key}.mp3"


def _line(pack: Pack, profile: Profile, text: str | None) -> dict | None:
    t = (text or "").strip()
    return {"text": t, "voice_url": voice_url(pack, profile, t)} if t else None


def _visual_out(pack: Pack, sc: Scene, visual: dict | None) -> dict | None:
    if not visual:
        return None
    v = dict(visual)
    if v.get("kind") == "image":
        v["src"] = pack.asset_url(f"{sc.base}/{v['src']}")
    return v


def scene_out(pack: Pack, tb: Textbook, unit, lesson, profile: Profile, sc: Scene) -> dict:
    acts = []
    for a in sc.activities:
        t = pack.topic(a.topic)
        item = {
            "id": a.id, "kind": a.kind, "topic_id": a.topic, "topic_title": t.title if t else "", "core": a.core,
            "instant": _instant(pack, profile, a), "title": a.display_title(),
            "entry": a.entry.model_dump(),
        }
        if a.kind == "notes":
            item["cards"] = [
                {"title": c.title, "text": c.text, "visual": _visual_out(pack, sc, c.visual), "say": c.speech(),
                 "voice_url": voice_url(pack, profile, c.speech())}
                for c in a.cards
            ]
            item["notes_url"] = f"/api/pack/topics/{a.topic}/notes?pack_id={pack.id}&profile_id={profile.id}"
        elif a.kind == "quiz":
            item["count"] = a.count or 3
        elif a.kind == "play":
            item["game"] = a.game
        elif a.kind == "material":
            item.update(materials_out(pack, tb, lesson, profile, a))
            item["instant"] = any(c["ready"] for c in item["materials"]) or bool(item["videos"])
        acts.append(item)
    return {
        "pack_id": pack.id, "textbook_id": tb.id, "lesson_id": lesson.id, "profile_id": profile.id,
        "lesson": {
            "id": lesson.id, "number": lesson.number, "title": lesson.title, "mapped": lesson.mapped,
            "unit": {"id": unit.id, "number": unit.number, "title": unit.title},
            "topics": [{"id": x, "title": pack.topic(x).title} for x in lesson.topics if pack.topic(x)],
        },
        "default": sc.default,
        "style": sc.style,
        "image_url": pack.asset_url(sc.image_rel()),
        "title": sc.title,
        "intro": _line(pack, profile, sc.intro),
        "why_hint": _line(pack, profile, sc.why_hint),
        "summary": _line(pack, profile, sc.summary),
        "sticker": sc.sticker.model_dump() if sc.sticker else None,
        "activities": acts,
        # 暂未收录的课：画里只展示的物件（课号课名 + 一行小字）与"问问小灯"入口；已收录的课 title_entry 为 null，
        # ask_entry 只在场景写了 free_ask 且那块物件没被活动占用时给（通用场景里没有演示的课：右边黑板 / 平板 = 问问小灯）
        "title_entry": sc.unmapped_title.model_dump() if sc.unmapped_title else None,
        "ask_entry": (sc.unmapped_ask or sc.free_ask).model_dump() if (sc.unmapped_ask or sc.free_ask) else None,
    }


def materials_out(pack: Pack, tb: Textbook, lesson, profile: Profile, a) -> dict:
    """学习资料面板：panel（文案）+ materials（讲义 / 课件 / 习题三张卡，ready = 有预生成文件、点开即得；
    没有的可请求现做）+ videos（本课知识点 ∩ 视频 topics、本学段可见、文件在的）+ expected_seconds（现做大约要多久）。"""
    from ..agent.generators.material import KINDS
    from ..config import get_settings

    panel = dict(a.panel or {})
    texts = panel.get("items") or {}
    ready = pack.lesson_materials(tb.id, lesson.id)
    cards = []
    for kind in ("handout", "slides", "exercises"):   # 卡片顺序：讲义 → 课件 → 习题
        fmt, fmt_name = KINDS[kind]
        it = ready.get(kind)
        t = texts.get(kind) or {}
        cards.append({
            "kind": kind, "label": t.get("label") or fmt_name, "sub": t.get("sub") or "", "format": fmt, "format_name": fmt_name,
            "ready": it is not None, "title": (it or {}).get("title"), "pages": (it or {}).get("pages"),
            "count": (it or {}).get("count"),
            "size_bytes": (it or {}).get("size_bytes"),
            "url": activities.material_url(pack, tb.id, lesson.id, kind, it["version"]) if it else None,
        })
    topic_ids = [t for t in lesson.topics if pack.has_topic(profile.id, t)]
    videos = [{
        "id": v.id, "title": v.title, "summary": v.summary, "duration_s": v.duration_s,
        "url": pack.asset_url(f"videos/{v.file}"),
        "poster_url": pack.asset_url(f"videos/{v.poster}") if v.poster else None,
    } for v in pack.videos_for(topic_ids, profile.id)]
    return {"panel": panel, "materials": cards, "videos": videos,
            "expected_seconds": get_settings().expected_seconds.for_generator("create_material", "material")}


def _instant(pack: Pack, profile: Profile, a) -> bool:
    """点开即得（不等模型）：quiz 看题库够不够；material 看有没有预生成文件；其余有预制内容就是（场景解析时已保证）。"""
    if a.kind == "material":
        return False   # scene_out 再按有没有预生成文件改
    if a.kind == "quiz":
        from ..agent import quizbank

        try:
            bank = quizbank.for_profile(quizbank.load_bank(pack.dir, a.topic), profile.id)
        except quizbank.BankError:
            return False
        return len(bank) >= (a.count or 3)
    if a.kind == "story":
        return pack.story_dir(a.story or f"{a.topic}.{profile.id}") is not None
    return True


# ---------------------------------------------------------------- 地图
def _auto_levels(n: int) -> list[tuple[float, float]]:
    """没有地图 yaml 的单元：关卡沿之字形从左下往右上排（插画百分比）。"""
    if n <= 0:
        return []
    out = []
    for i in range(n):
        # 右上角留给星星计数、顶上留给单元彩带：最后一关不超过 x 84% / y 30%（关卡名牌画在圆盘上方）
        x = 12 + (72 * i / (n - 1) if n > 1 else 36)
        y = 78 - (46 * i / (n - 1) if n > 1 else 20) + (5 if i % 2 else -5)
        out.append((round(x, 1), round(max(30, min(84, y)), 1)))
    return out


@router.get("/pack/{pack_id}/textbooks/{textbook_id}/units/{unit_id}/map")
def get_unit_map(pack_id: str, textbook_id: str, unit_id: str):
    pack = _pack_or_404(pack_id)
    tb = _textbook_or_404(pack, textbook_id)
    idx = next((i for i, u in enumerate(tb.units) if u.id == unit_id), None)
    if idx is None:
        raise HTTPException(404, f"教材 {tb.id} 没有单元 {unit_id}")
    unit = tb.units[idx]
    profile = pack.profile(tb.profile)
    m = pack.unit_map(tb.id, unit.id)
    by_lesson = {lv.lesson: lv for lv in (m.levels if m else [])}
    auto = _auto_levels(len(unit.lessons))
    levels = []
    for k, ls in enumerate(unit.lessons):
        lv = by_lesson.get(ls.id)
        if m is not None and lv is None:
            continue  # 地图上没画这一关
        x, y = (lv.x, lv.y) if lv is not None else auto[k]
        levels.append({
            "lesson_id": ls.id, "number": ls.number, "title": ls.title, "x": x, "y": y,
            "mapped": any(pack.has_topic(tb.profile, t) for t in ls.topics), "has_scene": pack.has_scene(tb.id, ls.id),
        })
    if m is not None:  # 按地图 yaml 的关卡顺序
        order = {lv.lesson: i for i, lv in enumerate(m.levels)}
        levels.sort(key=lambda x: order.get(x["lesson_id"], 0))
    return {
        "pack_id": pack.id, "textbook_id": tb.id, "profile_id": tb.profile,
        "unit": {"id": unit.id, "number": unit.number, "title": (m.title if m and m.title else unit.title)},
        "auto": m is None,
        "image_url": pack.asset_url(m.image_rel()) if m else None,
        "style": (m.style if m and m.style else None) or profile.scene_style or "kid",
        "intro": _line(pack, profile, m.intro) if m else None,
        "levels": levels,
        "chest": m.chest.model_dump() if m and m.chest else None,
        "units": [{"id": u.id, "number": u.number, "title": u.title, "has_map": pack.unit_map(tb.id, u.id) is not None}
                  for u in tb.units],
        "prev_unit": tb.units[idx - 1].id if idx > 0 else None,
        "next_unit": tb.units[idx + 1].id if idx + 1 < len(tb.units) else None,
    }


# ---------------------------------------------------------------- 场景课
@router.get("/pack/{pack_id}/textbooks/{textbook_id}/lessons/{lesson_id}/scene")
def get_scene(pack_id: str, textbook_id: str, lesson_id: str, profile_id: str | None = None):
    pack = _pack_or_404(pack_id)
    tb = _textbook_or_404(pack, textbook_id)
    hit = tb.lesson(lesson_id)
    if hit is None:
        raise HTTPException(404, f"教材 {tb.id} 没有这一课 {lesson_id}")
    pid = (profile_id or "").strip() or tb.profile
    if pid != tb.profile:
        raise HTTPException(404, f"教材 {tb.id} 不属于学段 {pid}")
    profile = pack.profile(pid)
    sc = pack.scene(tb.id, lesson_id, pid)
    if sc is None:
        raise HTTPException(404, f"学段 {pid} 不用场景形态（没有 scene_style）")
    unit, lesson = hit
    return scene_out(pack, tb, unit, lesson, profile, sc)


# ---------------------------------------------------------------- 素材与配音
@router.get("/pack/{pack_id}/asset/{path:path}")
def get_asset(pack_id: str, path: str):
    pack = _pack_or_404(pack_id)
    try:
        p = pack.asset_path(path)
    except ValueError:
        raise HTTPException(404, "没有这个素材")
    if not p.is_file():
        raise HTTPException(404, "没有这个素材")
    return FileResponse(p, media_type=_MEDIA_TYPES.get(p.suffix.lower()), headers=_CACHE)


@router.get("/pack/{pack_id}/material/{textbook_id}/{lesson_id}/{kind}")
def get_material(pack_id: str, textbook_id: str, lesson_id: str, kind: str, inline: bool = False, v: str | None = None):
    """预生成学习资料下载（文件名 = materials.json 里的 filename，缺省课名 + 资料名）。"""
    pack = _pack_or_404(pack_id)
    it = pack.lesson_materials(textbook_id, lesson_id).get(kind)
    if it is None:
        raise HTTPException(404, "这一课还没有这份资料")
    if v is not None and v != it["version"]:
        raise HTTPException(404, "这份资料已更新，请重新打开预览")
    p = it["path"]
    fmt = p.suffix.lstrip(".")
    name = str(it.get("filename") or f"{lesson_id}-{kind}.{fmt}")
    return FileResponse(p, media_type=_DOC_TYPES.get(fmt), filename=name,
                        content_disposition_type="inline" if inline else "attachment", headers={"Cache-Control": "no-cache"})


@router.get("/pack/{pack_id}/voice/{sha1}.mp3")
def get_voice(pack_id: str, sha1: str):
    pack = _pack_or_404(pack_id)
    p = pack.voice_path(sha1)
    if p is None or not p.is_file():
        raise HTTPException(404, "没有这段配音")
    return FileResponse(p, media_type="audio/mpeg", headers=_CACHE)


# ---------------------------------------------------------------- 活动
class ActivityIn(BaseModel):
    session_id: str
    activity_id: str
    textbook_id: str | None = None
    lesson_id: str | None = None
    new: bool = False
    material: Literal["handout", "slides", "exercises"] | None = None   # material 活动：handout / slides / exercises（不写 = 第一份有预生成文件的）
    live: bool = False            # material 活动：现场调模型生成（不用预生成文件）


def _session_lesson(db: Session, user: User, session_id: str, textbook_id: str | None, lesson_id: str | None):
    s = db.get(ChatSession, session_id)
    if s is None or s.user_id != user.id:
        raise HTTPException(404, "会话不存在")
    if not s.topic_id:
        raise HTTPException(400, "只有上课会话能打开场景活动")
    pack = _pack_or_404(s.pack_id)
    tb = pack.textbook((textbook_id or "").strip() or s.textbook_id)
    if tb is None:
        raise HTTPException(400, "会话没有教材，打不开场景活动")
    if tb.profile != s.profile_id:
        raise HTTPException(400, f"教材 {tb.id} 不属于这个会话的学段")
    hit = tb.lesson((lesson_id or "").strip() or s.lesson_id)
    if hit is None:
        raise HTTPException(400, "教材里没有这一课")
    return s, pack, tb, hit


@router.post("/lesson/activity")
async def post_activity(body: ActivityIn, db: Session = Depends(get_db), user: User = Depends(require_user)):
    s, pack, tb, (unit, lesson) = _session_lesson(db, user, body.session_id, body.textbook_id, body.lesson_id)
    sc = pack.scene(tb.id, lesson.id, s.profile_id)
    if sc is None:
        raise HTTPException(404, "这一课没有场景")
    act = sc.activity(body.activity_id)
    if act is None:
        raise HTTPException(404, f"这一课没有活动 {body.activity_id}")
    try:
        cover = pack.dir / sc.image_rel()
        res = await activities.open_activity(
            db, pack, s, tb, unit, lesson, act, style=sc.style or "kid", new=body.new,
            material=(body.material or None), live=body.live, cover=str(cover) if cover.is_file() else None,
        )
    except activities.ActivityError as e:
        raise HTTPException(500, str(e))
    except Exception as e:  # noqa: BLE001 —— 题库不够、模型补题也失败等
        raise HTTPException(502, f"活动没打开：{type(e).__name__}: {e}")
    return {
        "activity_id": act.id, "kind": act.kind,
        "artifact": public_artifact(res["artifact"]) if res["artifact"] else None,
        "reused": res["reused"], "message_id": res["message_id"], "fallback": res["fallback"], "event": res["event"],
        "lesson": lessons.lesson_state(db, pack, s),
        "progress": scene_progress.progress_of(
            sc, scene_progress.collect(db, pack, s.profile_id, user.id, tb.id).get((tb.id, lesson.id)), tb.id, lesson.id,
        ),
    }


@router.get("/lesson/progress")
def get_lesson_progress(
    textbook_id: str = Query(...),
    lesson_id: str = Query(...),
    db: Session = Depends(get_db),
    user: User = Depends(require_user),
):
    """本课进度（SceneProgress）。课程包 / 学段按账号的；教材要属于账号的学段。"""
    if not user.pack_id:
        raise HTTPException(404, "账号没有选学段")
    pack = _pack_or_404(user.pack_id)
    tb = _textbook_or_404(pack, textbook_id)
    if tb.profile != user.profile_id:
        raise HTTPException(404, f"教材 {tb.id} 不属于账号的学段")
    if tb.lesson(lesson_id) is None:
        raise HTTPException(404, "教材里没有这一课")
    return scene_progress.lesson_progress(db, pack, tb.profile, tb, lesson_id, user_id=user.id)


def scene_progress_for_event(db: Session, pack: Pack, session: ChatSession, payload: dict | None, user_id: str) -> dict | None:
    """POST /api/learner/events 的附加字段 scene_progress：事件所指产物（payload.artifact_id）带课 id 就按它，
    否则按会话面包屑；会话没有教材 / 课或学段不用场景形态时 None。"""
    tb_id, ls_id = session.textbook_id, session.lesson_id
    aid = (payload or {}).get("artifact_id")
    if aid:
        found = None
        for m in session.messages:
            for a in m.artifacts or []:
                if a.get("id") == aid:
                    found = (a.get("meta") or {})
        if found and found.get("textbook_id") and found.get("lesson_id"):
            tb_id, ls_id = found["textbook_id"], found["lesson_id"]
    tb = pack.textbook(tb_id)
    if tb is None or not ls_id or tb.lesson(ls_id) is None:
        return None
    sc = pack.scene(tb.id, ls_id, session.profile_id)
    if sc is None:
        return None
    data = scene_progress.collect(db, pack, session.profile_id, user_id, tb.id).get((tb.id, ls_id))
    return scene_progress.progress_of(sc, data, tb.id, ls_id)


__all__ = ["router", "scene_progress_for_event", "voice_url"]
