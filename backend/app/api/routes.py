from __future__ import annotations

import base64
import json
import threading
from collections.abc import AsyncIterator
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile
from fastapi.responses import StreamingResponse
from sqlalchemy import and_, delete as sa_delete, exists, or_, select, update as sa_update
from sqlalchemy.orm import Session

from ..agent import orchestrator
from ..agent.generators.base import public_artifact
from ..auth.service import current_user, current_user_id, require_user
from ..config import get_settings
from ..db.base import get_db
from ..db.models import HIDDEN_MARKERS, ChatSession, Message, User
from ..learner import achievements as achievements_mod
from ..learner import graph as graphs
from ..learner import lesson as lessons
from ..learner import report as reports
from ..learner import scene as scene_progress
from ..learner import service as learner
from ..learner import stickers as stickers_mod
from ..packs.loader import Pack, Textbook, default_pack_id, get_pack, load_catalog
from ..speech import asr, tts
from . import schemas

router = APIRouter(prefix="/api")

# 强制登录（main.py 的全局依赖 enforce_login）：除 /health、/catalog、/pack* 外都要登录，current_user_id 必有值。
# 数据隔离：会话与学习记录一律按 current_user_id 过滤，访问别人的会话一律 404（不暴露"存在但无权"）。
#
# 多课程包（比赛版施工说明 §5）：课程包按 请求参数 pack_id → 会话的 pack_id → 账号的 pack_id → default_pack 依次取
# （_pack 依赖管 query / 账号 / 默认；带会话的接口用 _session_pack）。学段 profile_id 同理：参数 → 账号的（同一课程包时）→
# 课程包的 default_profile。教材 textbook_id：参数 → 账号的（属于该课程包与学段时）。


def _get_pack_or(pack_id: str, status: int) -> Pack:
    try:
        return get_pack(pack_id)
    except FileNotFoundError:
        raise HTTPException(status, f"没有课程包 {pack_id}")
    except Exception as e:  # noqa: BLE001 —— 课程包内容校验不过
        raise HTTPException(500, f"课程包 {pack_id} 加载失败：{type(e).__name__}: {e}")


def _pack(pack_id: str | None = Query(None), user: User | None = Depends(current_user)) -> Pack:
    """请求参数 pack_id（不存在 404）→ 账号的课程包（加载不了就跳过）→ default_pack。"""
    pid = (pack_id or "").strip()
    if pid:
        return _get_pack_or(pid, 404)
    if user is not None and user.pack_id:
        try:
            return get_pack(user.pack_id)
        except Exception:  # noqa: BLE001 —— 账号上记的课程包没了：退回默认
            pass
    return _get_pack_or(default_pack_id(), 500)


def _session_pack(s: ChatSession) -> Pack:
    """会话所属的课程包（不再与"当前包"比对）。"""
    return _get_pack_or(s.pack_id, 400)


def _profile_id(pack: Pack, profile_id: str | None, user: User | None) -> str:
    """参数（不存在 404）→ 账号的学段（账号的课程包就是这个包时）→ pack.default_profile。"""
    pid = (profile_id or "").strip()
    if pid:
        if not pack.has_profile(pid):
            raise HTTPException(404, f"课程包 {pack.id} 没有 profile {pid}")
        return pid
    if user is not None and user.pack_id == pack.id and pack.has_profile(user.profile_id):
        return user.profile_id
    return pack.default_profile


def _textbook(pack: Pack, profile_id: str, textbook_id: str | None, user: User | None) -> Textbook | None:
    """参数（不存在或不属于该学段 404）→ 账号的教材（属于该包与学段时）→ None。"""
    tid = (textbook_id or "").strip()
    if tid:
        tb = pack.textbook(tid)
        if tb is None:
            raise HTTPException(404, f"课程包 {pack.id} 没有教材 {tid}")
        if tb.profile != profile_id:
            raise HTTPException(404, f"教材 {tid} 不属于学段 {profile_id}")
        return tb
    if user is not None and user.textbook_id:
        tb = pack.textbook(user.textbook_id)
        if tb is not None and tb.profile == profile_id:
            return tb
    return None


# 上课会话"先查后插"：同一 (账号, profile, 知识点) 并发创建（前端双击 / StrictMode 双发）会建出两个，
# 进程内串行化这一段（单机单进程部署足够）。
_LESSON_CREATE_LOCK = threading.Lock()


def _owned_session(db: Session, session_id: str, user_id: str) -> ChatSession:
    s = db.get(ChatSession, session_id)
    if s is None or s.user_id != user_id:
        raise HTTPException(404, "会话不存在")
    return s


@router.get("/health")
def health():
    return {"ok": True}


@router.get("/catalog")
def get_catalog():
    """学段 → 课程包 / profile → 可选教材（免登录，选择面板用）。教材带单元 / 课 / 已映射课数。
    catalog.yaml 里 `hidden: true` 的学段（如大学）不返回；已经在这个学段的老账号照常能用（按账号的 pack_id 取包）。"""
    cat = load_catalog()
    stages = []
    for st in cat.visible_stages():
        pack = get_pack(st.pack)  # load_catalog 已保证能加载
        stages.append({
            "id": st.id, "name": st.name, "grades": st.grades, "pack": st.pack, "profile": st.profile,
            "pack_name": pack.name, "profile_name": pack.profile(st.profile).name,
            "textbooks": [graphs.textbook_meta(pack.textbook(t)) for t in st.textbooks if pack.textbook(t)],
        })
    return {"stages": stages, "default": cat.default.model_dump()}


@router.get("/pack", response_model=schemas.PackOut)
def get_pack_info(pack: Pack = Depends(_pack)):
    return schemas.PackOut(
        id=pack.id, name=pack.name, description=pack.description, default_profile=pack.default_profile,
        profiles=[p.model_dump() for p in pack.profiles], textbooks=list(pack.textbooks),
    )


@router.get("/pack/syllabus/{profile_id}", response_model=list[schemas.ChapterOut])
def get_syllabus(profile_id: str, pack: Pack = Depends(_pack)):
    if not pack.has_profile(profile_id):
        raise HTTPException(404, f"课程包 {pack.id} 没有 profile {profile_id}")
    nums = pack.topic_numbers(profile_id)
    out = []
    for ci, ch in enumerate(pack.chapters, start=1):
        topics = [t for t in ch.topics if t.id in nums]
        if topics:
            out.append(
                schemas.ChapterOut(
                    id=ch.id,
                    index=ci,
                    number=pack.chapter_number(ch),
                    title=ch.title,
                    book_pages=list(ch.book_pages),
                    topics=[
                        schemas.TopicOut(
                            id=t.id, title=t.title, summary=t.summary, number=nums[t.id][1], optional=t.optional,
                            prerequisites=pack.prerequisites_for(profile_id, t), profiles=list(t.profiles),
                            depth=dict(t.depth), resources=[r.model_dump() for r in t.resources],
                        )
                        for t in topics
                    ],
                )
            )
    return out


@router.get("/pack/topics/{topic_id}/notes")
def get_topic_notes(
    topic_id: str,
    profile_id: str | None = None,
    pack: Pack = Depends(_pack),
    user: User | None = Depends(current_user),
):
    """本节讲义要点：课程包 docs/<topic_id>.md（免登录，GET /api/pack* 已放行），按学段小节 `## <profile>` 过滤
    （本学段没有小节时取最近学段的，见 Pack.notes_markdown）。
    只认 syllabus 里有的知识点（顺带挡住路径穿越）；没有这一节或没有讲义文件 → 404。"""
    topic = pack.topic(topic_id)
    if topic is None:
        raise HTTPException(404, "没有这个知识点")
    pid = _profile_id(pack, profile_id, user)
    md = pack.notes_markdown(topic.id, pid)
    if md is None:
        raise HTTPException(404, "这一节还没有讲义要点")
    return {"topic_id": topic.id, "title": topic.title, "pack_id": pack.id, "profile_id": pid, "markdown": md}


@router.get("/pack/{pack_id}/textbooks/{textbook_id}")
def get_textbook(pack_id: str, textbook_id: str):
    """教材目录：册 → 单元 → 课（带 mapped 与 topics[{id, title}]）（免登录）。"""
    pack = _get_pack_or(pack_id, 404)
    tb = pack.textbook(textbook_id)
    if tb is None:
        raise HTTPException(404, f"课程包 {pack.id} 没有教材 {textbook_id}")
    units = []
    for u in tb.units:
        lessons_out = []
        for ls in u.lessons:
            tops = [pack.topic(t) for t in ls.topics]
            lessons_out.append({
                "id": ls.id, "number": ls.number, "title": ls.title, "page": ls.first_page, "pages": list(ls.pages),
                "mapped": ls.mapped, "topics": [{"id": t.id, "title": t.title} for t in tops if t is not None],
                "sections": [sec.model_dump() for sec in ls.sections],
            })
        units.append({"id": u.id, "number": u.number, "title": u.title, "page": u.page, "lessons": lessons_out})
    return {"pack_id": pack.id, **graphs.textbook_meta(tb), "units": units}


def _session_out(s: ChatSession, pack: Pack) -> schemas.SessionOut:
    """会话摘要（列表 / 详情 / 改名共用）：上课会话带知识点引用（节号取 syllabus 的 number）。"""
    out = schemas.SessionOut.model_validate(s, from_attributes=True)
    ref = pack.topic_ref(s.profile_id, s.topic_id) if s.topic_id else None
    out.topic = schemas.TopicRef(**ref) if ref else None
    return out


@router.post("/sessions", response_model=schemas.SessionOut)
def create_session(
    body: schemas.SessionCreate,
    db: Session = Depends(get_db),
    user: User = Depends(require_user),
):
    """新建会话。课程包 / 学段 / 教材按 body → 账号 → 默认依次取（不存在 400）。
    带 topic_id = 上课会话：同一 (账号, 课程包, 学段, 知识点) 已有就直接返回已有的（有新的 textbook_id / lesson_id 就更新面包屑）。"""
    uid = user.id
    try:
        pack = _pack(body.pack_id, user)
        profile_id = _profile_id(pack, body.profile_id, user)
        tb = _textbook(pack, profile_id, body.textbook_id, user)
    except HTTPException as e:
        raise HTTPException(400, e.detail)
    lesson_id = (body.lesson_id or "").strip() or None
    if lesson_id and (tb is None or tb.lesson(lesson_id) is None):
        raise HTTPException(400, f"教材里没有这一课 {lesson_id}")
    textbook_id = tb.id if tb else None
    topic_id = (body.topic_id or "").strip() or None
    if not topic_id:
        s = ChatSession(user_id=uid, pack_id=pack.id, profile_id=profile_id, textbook_id=textbook_id, lesson_id=lesson_id)
        db.add(s)
        db.commit()
        return _session_out(s, pack)
    if not pack.has_topic(profile_id, topic_id):
        raise HTTPException(400, f"课程包里没有知识点 {topic_id}")

    def reuse(s: ChatSession) -> schemas.SessionOut:
        changed = False
        if textbook_id and s.textbook_id != textbook_id:
            s.textbook_id, s.lesson_id, changed = textbook_id, lesson_id, True
        elif lesson_id and s.lesson_id != lesson_id:
            s.lesson_id, changed = lesson_id, True
        if changed:  # 只改面包屑，不动 updated_at（不该把会话顶到最前）
            db.execute(
                sa_update(ChatSession).where(ChatSession.id == s.id)
                .values(textbook_id=s.textbook_id, lesson_id=s.lesson_id, updated_at=s.updated_at)
                .execution_options(synchronize_session=False)
            )
            db.commit()
            db.refresh(s)
        return _session_out(s, pack)

    existing = lessons.find_lesson_session(db, pack.id, profile_id, topic_id, uid)
    if existing is not None:
        return reuse(existing)
    with _LESSON_CREATE_LOCK:
        db.rollback()  # 结束之前的读事务，锁内的重查才看得到别的请求刚提交的会话（MySQL 可重复读）
        existing = lessons.find_lesson_session(db, pack.id, profile_id, topic_id, uid)
        if existing is not None:
            return reuse(existing)
        s = ChatSession(
            user_id=uid, pack_id=pack.id, profile_id=profile_id, topic_id=topic_id, title=pack.topic(topic_id).title,
            textbook_id=textbook_id, lesson_id=lesson_id,
        )
        db.add(s)
        db.commit()
    return _session_out(s, pack)


def _naive_utc(dt: datetime) -> datetime:
    """库里的时间列是 naive UTC；游标两端统一成 naive 再比较。"""
    return dt.astimezone(timezone.utc).replace(tzinfo=None) if dt.tzinfo else dt


def _encode_cursor(s: ChatSession) -> str:
    raw = f"{_naive_utc(s.updated_at).isoformat()}|{s.id}"
    return base64.urlsafe_b64encode(raw.encode()).decode().rstrip("=")


def _decode_cursor(cursor: str) -> tuple[datetime, str]:
    try:
        raw = base64.urlsafe_b64decode(cursor + "=" * (-len(cursor) % 4)).decode()
        at_str, sep, sid = raw.rpartition("|")
        if not sep or not sid:
            raise ValueError("游标格式不对")
        return _naive_utc(datetime.fromisoformat(at_str)), sid
    except Exception:  # noqa: BLE001 —— 任何解析失败都当成坏游标
        raise HTTPException(400, "游标无效")


@router.get("/sessions", response_model=schemas.SessionList)
def list_sessions(
    limit: int = Query(30),
    cursor: str | None = Query(None),
    kind: str | None = Query(None),
    profile_id: str | None = Query(None),
    db: Session = Depends(get_db),
    pack: Pack = Depends(_pack),
    uid: str = Depends(current_user_id),
):
    """游标分页（updated_at DESC, id DESC）。

    自由提问：只有开场、没有真正用户消息的不进列表；上课会话：开过场（有任何消息）就进列表。
    可选过滤：`kind=free` 只要自由提问会话（topic_id 为空）；`profile_id` 传了才按学段过滤。
    """
    limit = max(1, min(limit, 100))
    has_user_msg = (
        exists()
        .where(Message.session_id == ChatSession.id)
        .where(Message.role == "user")
        .where(Message.content.not_in(HIDDEN_MARKERS))
    )
    has_any_msg = exists().where(Message.session_id == ChatSession.id)
    stmt = select(ChatSession).where(
        ChatSession.pack_id == pack.id,
        learner.owner(ChatSession.user_id, uid),
        or_(has_user_msg, and_(ChatSession.topic_id.is_not(None), has_any_msg)),
    )
    if (kind or "").strip() == "free":
        stmt = stmt.where(ChatSession.topic_id.is_(None))
    if (profile_id or "").strip():
        stmt = stmt.where(ChatSession.profile_id == profile_id.strip())
    if cursor:
        c_at, c_id = _decode_cursor(cursor)
        stmt = stmt.where(
            or_(
                ChatSession.updated_at < c_at,
                and_(ChatSession.updated_at == c_at, ChatSession.id < c_id),
            )
        )
    stmt = stmt.order_by(ChatSession.updated_at.desc(), ChatSession.id.desc()).limit(limit + 1)
    rows = list(db.scalars(stmt))
    next_cursor = _encode_cursor(rows[limit - 1]) if len(rows) > limit else None
    return schemas.SessionList(
        items=[_session_out(s, pack) for s in rows[:limit]],
        next_cursor=next_cursor,
    )


def _message_out(m) -> schemas.MessageOut:
    """消息输出：产物一律走公开版本（编程题的隐藏用例 / 参考答案只留在库里，服务端判题读库）。"""
    out = schemas.MessageOut.model_validate(m, from_attributes=True)
    if out.artifacts:
        out.artifacts = [public_artifact(a) for a in out.artifacts]
    return out


@router.get("/sessions/{session_id}", response_model=schemas.SessionDetail)
def get_session(session_id: str, db: Session = Depends(get_db), uid: str = Depends(current_user_id)):
    s = _owned_session(db, session_id, uid)
    pack = _session_pack(s)
    data = _session_out(s, pack).model_dump()
    data["messages"] = [_message_out(m) for m in s.messages if m.content not in HIDDEN_MARKERS]
    data["lesson"] = lessons.lesson_state(db, pack, s)
    data["demo_reviews"] = orchestrator.reviewed_demos(s)
    return data


@router.patch("/sessions/{session_id}", response_model=schemas.SessionOut)
def rename_session(
    session_id: str,
    body: schemas.SessionPatch,
    db: Session = Depends(get_db),
    uid: str = Depends(current_user_id),
):
    """改标题。刻意不动 updated_at——改名不该把会话顶到列表最前。

    updated_at 有 onupdate，Core update 会自动给它塞新值，所以显式把原值写回去。
    """
    s = _owned_session(db, session_id, uid)
    pack = _session_pack(s)
    title = (body.title or "").strip()[:200]
    if not title:
        raise HTTPException(400, "标题不能为空")
    db.execute(
        sa_update(ChatSession)
        .where(ChatSession.id == session_id)
        .values(title=title, updated_at=s.updated_at)
        .execution_options(synchronize_session=False)
    )
    db.commit()
    db.refresh(s)
    return _session_out(s, pack)


@router.delete("/sessions/{session_id}")
def delete_session(session_id: str, db: Session = Depends(get_db), uid: str = Depends(current_user_id)):
    """删会话 + 该会话的消息。

    SQLite 默认不开外键约束，MySQL 的 ON DELETE CASCADE 也只在有外键时生效，
    所以显式先删 messages，不依赖数据库级联。
    learner_events.session_id 保留不动（只是指向一个已删除的会话），
    学习记录按 (user, pack, profile, topic) 统计，不靠 session_id 关联。
    """
    _owned_session(db, session_id, uid)
    db.execute(sa_delete(Message).where(Message.session_id == session_id))
    db.execute(sa_delete(ChatSession).where(ChatSession.id == session_id))
    db.commit()
    return {"ok": True}


@router.post("/learner/events")
def post_learner_event(
    body: schemas.LearnerEventIn,
    db: Session = Depends(get_db),
    uid: str = Depends(current_user_id),
):
    """记学习事件。返回 {ok, event_id, mastery: {…MasteryOut, before, after} | null, lesson: LessonState | null,
    new_badges: [{id, title, desc, earned, earned_at}]（这次新得的徽章，可能为空）}。课程包取会话的。

    知识点取值见 lesson.event_topic：只接受课程包里的知识点；上课会话里缺省 / 越界 / 与产物不符的记到本节知识点上。
    本节的闯关练习用更大的平滑系数（lesson.event_alpha）。
    """
    session = _owned_session(db, body.session_id, uid)
    pack = _session_pack(session)
    topic_id = lessons.event_topic(pack, session, body.topic_id, body.payload)
    ev, mastery = learner.record_event(
        db,
        pack_id=pack.id,
        profile_id=session.profile_id,
        kind=body.kind,
        topic_id=topic_id,
        payload=body.payload,
        session_id=session.id,
        alpha=lessons.event_alpha(session, body.kind, topic_id),
        user_id=uid,
    )
    m_out = None
    if mastery is not None:
        p = ev.payload or {}
        m_out = {
            **_mastery_out(mastery, pack).model_dump(mode="json"),
            "before": p.get("mastery_before", mastery.score),
            "after": p.get("mastery_after", mastery.score),
        }
    lesson = lessons.lesson_state(db, pack, session) if session.topic_id else None
    from .game import scene_progress_for_event  # 游戏版：本课进度（会话带教材 / 课、学段用场景形态时才有）

    try:
        sp = scene_progress_for_event(db, pack, session, body.payload, uid) if session.topic_id else None
    except Exception:  # noqa: BLE001 —— 星星算错不能挡住学习记录
        sp = None
    return {"ok": True, "event_id": ev.id, "mastery": m_out, "lesson": lesson,
            "new_badges": getattr(ev, "new_badges", None) or [], "scene_progress": sp}


def _mastery_out(m, pack: Pack) -> schemas.MasteryOut:
    t = pack.topic(m.topic_id)
    return schemas.MasteryOut(
        topic_id=m.topic_id,
        profile_id=m.profile_id,
        title=t.title if t else m.topic_id,
        score=m.score,
        attempts=m.attempts,
        updated_at=m.updated_at,
    )


@router.get("/learner/mastery", response_model=list[schemas.MasteryOut])
def get_mastery(
    profile_id: str | None = None,
    db: Session = Depends(get_db),
    pack: Pack = Depends(_pack),
    uid: str = Depends(current_user_id),
):
    """掌握度（每条带 profile_id；数据结构版只有一个 profile，不传就是全部）。"""
    return [_mastery_out(m, pack) for m in learner.all_mastery(db, pack.id, profile_id, user_id=uid)]


@router.delete("/learner/mastery")
def reset_mastery(
    profile_id: str | None = None,
    db: Session = Depends(get_db),
    pack: Pack = Depends(_pack),
    uid: str = Depends(current_user_id),
):
    """清空当前账号的学习记录（掌握度 + 事件）。"""
    n = learner.reset(db, pack.id, profile_id, user_id=uid)
    return {"ok": True, "deleted": n}




@router.get("/learner/map")
def get_learner_map(
    profile_id: str | None = None,
    db: Session = Depends(get_db),
    pack: Pack = Depends(_pack),
    user: User = Depends(require_user),
):
    """学习地图：章（章号 / 教材页码）/ 节（节号 / 选学）/ 掌握度 / 状态（mastered > current > next > learning > ready，不锁节）
    + 建议 + 最近的学习。"""
    profile_id = _profile_id(pack, profile_id, user)
    return {"pack_id": pack.id, **lessons.learner_map(db, pack, profile_id, user.id)}


@router.get("/learner/overview")
def get_learner_overview(
    profile_id: str | None = None,
    db: Session = Depends(get_db),
    pack: Pack = Depends(_pack),
    user: User = Depends(require_user),
):
    """首页三卡（继续上课 / 下一节 / 该复习了）+ 已掌握 / 总节数。"""
    profile_id = _profile_id(pack, profile_id, user)
    return lessons.overview(db, pack, profile_id, user.id)


@router.get("/learner/textbook")
def get_learner_textbook(
    profile_id: str | None = None,
    textbook_id: str | None = None,
    db: Session = Depends(get_db),
    pack: Pack = Depends(_pack),
    user: User = Depends(require_user),
):
    """教材目录 + 每课掌握度（所含知识点平均）+ 状态 new / learning / mastered / unmapped
    + 游戏版星星（每课 stars / passed / core_done / core_total，每单元 stars / stars_max，totals.stars / stars_max）。
    textbook_id 缺省 = 账号的教材，再缺省该学段的第一本；都没有 404。"""
    profile_id = _profile_id(pack, profile_id, user)
    tb = _textbook(pack, profile_id, textbook_id, user)
    if tb is None:
        tb = next(iter(pack.textbooks_for(profile_id)), None)
    if tb is None:
        raise HTTPException(404, f"学段 {profile_id} 没有教材")
    out = graphs.textbook_progress(db, pack, profile_id, tb, user_id=user.id)
    return scene_progress.attach_stars(out, scene_progress.textbook_stars(db, pack, profile_id, tb, user_id=user.id))


@router.get("/learner/graph")
def get_learner_graph(
    profile_id: str | None = None,
    textbook_id: str | None = None,
    db: Session = Depends(get_db),
    pack: Pack = Depends(_pack),
    user: User = Depends(require_user),
):
    """知识图谱：{nodes[{id,title,number,module,module_title,mastery,status,in_textbook,depth,layer,optional}],
    edges[{from,to}], path[], reasons{}, interests{topics[],modalities[]}, pack_id, profile_id, textbook_id}。"""
    profile_id = _profile_id(pack, profile_id, user)
    tb = _textbook(pack, profile_id, textbook_id, user)
    return graphs.graph(db, pack, profile_id, user_id=user.id, textbook=tb)


@router.get("/learner/achievements")
def get_learner_achievements(
    profile_id: str | None = None,
    db: Session = Depends(get_db),
    pack: Pack = Depends(_pack),
    user: User = Depends(require_user),
):
    """{streak_days, stars_total, quizzes_done, badges[{id,title,desc,earned,earned_at}], recent_badge?}。
    先补发规则已满足但还没发的徽章（演示账号的种子记录不经 record_event，连续学习这类徽章在这里补上；幂等）。"""
    profile_id = _profile_id(pack, profile_id, user)
    achievements_mod.check_badges(db, pack.id, profile_id, user_id=user.id)
    return achievements_mod.achievements(db, pack.id, profile_id, user_id=user.id)


@router.get("/learner/stickers")
def get_learner_stickers(
    profile_id: str | None = None,
    textbook_id: str | None = None,
    db: Session = Depends(get_db),
    pack: Pack = Depends(_pack),
    user: User = Depends(require_user),
):
    """游戏版贴纸册：{textbook_id, earned, total, stickers[{id, title, lesson_id, lesson_number, lesson_title, unit_id,
    unit_number, unit_title, earned, earned_at, stars}]}。只列有专属场景且写了 sticker 的课；earned = 已过关
    （与 /api/learner/textbook 的 passed 同一套推算）。教材缺省同 /api/learner/textbook。"""
    profile_id = _profile_id(pack, profile_id, user)
    tb = _textbook(pack, profile_id, textbook_id, user)
    if tb is None:
        tb = next(iter(pack.textbooks_for(profile_id)), None)
    if tb is None:
        raise HTTPException(404, f"学段 {profile_id} 没有教材")
    return stickers_mod.stickers(db, pack, profile_id, tb, user_id=user.id)


@router.get("/learner/recommend")
def get_learner_recommend(
    profile_id: str | None = None,
    textbook_id: str | None = None,
    db: Session = Depends(get_db),
    pack: Pack = Depends(_pack),
    user: User = Depends(require_user),
):
    """{next[{topic_id,title,reason}], review[{topic_id,title,reason}], resources[{topic_id,kind,title,url,note,reason}]}。"""
    profile_id = _profile_id(pack, profile_id, user)
    tb = _textbook(pack, profile_id, textbook_id, user)
    return graphs.recommend(db, pack, profile_id, user_id=user.id, textbook=tb)


@router.get("/learner/report")
def get_learner_report(
    profile_id: str | None = None,
    days: int = Query(7, ge=1, le=90),
    db: Session = Depends(get_db),
    pack: Pack = Depends(_pack),
    user: User = Depends(require_user),
):
    """一页学习报告：最近 days 天（按本机本地日期，含今天）的练习、编程通过率、掌握度变化、每日活动、小灯的话、
    兴趣偏好 interests、近 30 天日历 calendar。纯规则生成。"""
    profile_id = _profile_id(pack, profile_id, user)
    return reports.build_report(
        db, pack, profile_id, days=days, user_id=user.id, username=user.display_name or user.username
    )


@router.get("/learner/events", response_model=list[schemas.LearnerEventOut])
def get_learner_events(
    profile_id: str | None = None,
    db: Session = Depends(get_db),
    pack: Pack = Depends(_pack),
    uid: str = Depends(current_user_id),
):
    return learner.recent_events(db, pack.id, profile_id, user_id=uid)


# ---------------------------------------------------------------- 语音
@router.get("/speech/status")
def speech_status():
    """ASR 模型是否已加载（前端据此把麦克风按钮标成"准备中"）+ 朗读引擎配置。"""
    sp = get_settings().speech
    return {**asr.status(), "tts_engine": sp.tts_engine, "tts_fallback_seconds": sp.tts_fallback_seconds}


@router.post("/speech/asr")
async def speech_asr(file: UploadFile = File(...)):
    """浏览器录音（webm/ogg/mp4/wav）→ 文字。"""
    audio = await file.read()
    if len(audio) < 200:
        raise HTTPException(400, "录音太短")
    suffix = ""
    if file.filename and "." in file.filename:
        suffix = "." + file.filename.rsplit(".", 1)[-1].lower()[:5]
    elif file.content_type:
        suffix = {"audio/webm": ".webm", "audio/ogg": ".ogg", "audio/mp4": ".m4a", "audio/wav": ".wav"}.get(
            file.content_type.split(";")[0], ".webm"
        )
    try:
        return await asr.transcribe(audio, suffix)
    except Exception as e:  # noqa: BLE001
        raise HTTPException(500, f"识别失败：{type(e).__name__}: {e}")


@router.post("/speech/tts")
async def speech_tts(body: schemas.TtsIn, pack: Pack = Depends(_pack)):
    """开始朗读一段回答：缓存命中给静态 mp3 URL，否则起后台合成任务、给流式 URL。"""
    profile = None
    if body.profile_id:
        try:
            profile = pack.profile(body.profile_id)
        except KeyError:
            profile = None
    try:
        return tts.start(body.text, profile)
    except ValueError as e:
        raise HTTPException(400, str(e))


@router.get("/speech/tts/{job_id}.mp3")
async def speech_tts_stream(job_id: str):
    """边合成边发的 mp3（chunked）。前端走 app/api/speech/tts 的透传 route，rewrites 会整段缓冲。"""
    job = tts.get_job(job_id)
    if job is None:
        raise HTTPException(404, "朗读任务不存在或已过期")
    return StreamingResponse(
        tts.stream(job),
        media_type="audio/mpeg",
        headers={"Cache-Control": "no-cache, no-transform", "X-Accel-Buffering": "no", "Accept-Ranges": "none"},
    )


def _sse(event: dict) -> str:
    return f"data: {json.dumps(event, ensure_ascii=False)}\n\n"


@router.post("/chat")
async def chat(
    body: schemas.ChatIn,
    db: Session = Depends(get_db),
    user: User = Depends(require_user),
):
    uid = user.id
    session = _owned_session(db, body.session_id, uid)
    pack = _session_pack(session)
    if body.intent in ("summary", "demo_review"):
        if not session.topic_id:
            raise HTTPException(400, "只有上课会话可以做小结" if body.intent == "summary" else "只有上课会话会自动点评演示")
        text = None
    else:
        text = body.text.strip() if body.text else None
        if body.text is not None and not text:
            raise HTTPException(400, "消息不能为空")

    async def gen() -> AsyncIterator[str]:
        try:
            async for ev in orchestrator.respond(
                db, session, pack, text, voice=body.voice, intent=body.intent,
                workspace=body.workspace.model_dump() if body.workspace else None,
            ):
                if ev.get("type") == "artifact":  # 存库的是完整产物，发给前端的去掉私有字段
                    ev = {**ev, "artifact": public_artifact(ev.get("artifact"))}
                yield _sse(ev)
        except Exception as e:  # noqa: BLE001 —— 流已经开始，只能把错误当事件发出去
            yield _sse({"type": "error", "message": f"{type(e).__name__}: {e}"})

    return StreamingResponse(
        gen(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
