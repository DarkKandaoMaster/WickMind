"""数据库连接与初始化。

启动时自动建库（MySQL）和建表；DATABASE_URL 为空时退回 data/wickmind.db（SQLite），
方便测试和没有 MySQL 的机器。
"""

from __future__ import annotations

import logging
from collections.abc import AsyncGenerator

from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine, make_url
from sqlalchemy.orm import Session, sessionmaker

from ..config import DATA_DIR, get_settings
from .models import Base

log = logging.getLogger("wickmind")

_engine: Engine | None = None
_SessionLocal: sessionmaker[Session] | None = None


def _resolve_url() -> str:
    url = get_settings().database_url
    return url or f"sqlite:///{(DATA_DIR / 'wickmind.db').as_posix()}"


def _ensure_mysql_database(url_str: str) -> None:
    url = make_url(url_str)
    if not url.drivername.startswith("mysql") or not url.database:
        return
    server = create_engine(url._replace(database=None))
    with server.connect() as conn:
        conn.execute(
            text(f"CREATE DATABASE IF NOT EXISTS `{url.database}` CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci")
        )
        conn.commit()
    server.dispose()


def get_engine() -> Engine:
    global _engine
    if _engine is None:
        url = _resolve_url()
        _ensure_mysql_database(url)
        # 连接池放宽到 10 + 40（默认 5 + 10）：课堂上几十个学生每 2 s 轮询一次，SSE 对话还会长时间占着连接
        kwargs = {"pool_pre_ping": True, "pool_size": 10, "max_overflow": 40}
        if url.startswith("sqlite"):
            kwargs["connect_args"] = {"check_same_thread": False}
        _engine = create_engine(url, **kwargs)
    return _engine


def init_db() -> None:
    engine = get_engine()
    Base.metadata.create_all(engine)
    _migrate(engine)


def _migrate(engine: Engine) -> None:
    """极简迁移：每张表各自检查缺什么列，缺就补（幂等，可以重复跑）。

    1. mastery.profile_id（2026-09-21 之前掌握度按课程包共享）。
    2. chat_sessions / learner_events / mastery 的 user_id：所属账号，老数据一律是未登录（NULL）。
    3. messages.voice：标记是不是语音输入，老数据一律当 False。
    4. chat_sessions.topic_id：上课会话绑定的知识点，老会话一律是自由提问（NULL）。
    5. mastery 唯一索引 (pack, profile, topic) → (user, pack, profile, topic)（2026-09-24 接登录）。
    6. 未登录（user_id NULL）的 mastery 重复行去重（唯一索引管不到 NULL，并发写入可能多出一行），保留分数高的。
    7. users.username_lower：用户名小写副本 + 唯一索引，回填老账号。
    8. users.role / display_name / class_id（2026-10-25 数据结构版：角色 + 班级），老账号一律 student。
    9. invite_codes（2026-10-25 阶段三：邀请码注册）：create_all 已建，这里再 checkfirst 建一次（幂等）。
    users / auth_tokens / classes / assignments / invite_codes 是新表，create_all 直接建。
    阶段三起强制登录：老库里 user_id 为 NULL 的匿名会话 / 事件 / 掌握度不删，只是没有账号看得到。
    """
    from sqlalchemy import inspect

    insp = inspect(engine)
    tables = set(insp.get_table_names())

    if "mastery" in tables and "profile_id" not in {c["name"] for c in insp.get_columns("mastery")}:
        _migrate_mastery_profile(engine, insp)
        insp = inspect(engine)  # 结构变了，重新取一份

    for table in ("chat_sessions", "learner_events", "mastery"):
        if table not in tables:
            continue
        if "user_id" not in {c["name"] for c in insp.get_columns(table)}:
            with engine.begin() as conn:
                # SQLite 与 MySQL 语法一致
                conn.execute(text(f"ALTER TABLE {table} ADD COLUMN user_id VARCHAR(64) NULL"))

    if "messages" in tables and "voice" not in {c["name"] for c in insp.get_columns("messages")}:
        with engine.begin() as conn:
            conn.execute(text("ALTER TABLE messages ADD COLUMN voice BOOLEAN NULL DEFAULT 0"))

    if "chat_sessions" in tables and "topic_id" not in {c["name"] for c in insp.get_columns("chat_sessions")}:
        with engine.begin() as conn:
            conn.execute(text("ALTER TABLE chat_sessions ADD COLUMN topic_id VARCHAR(64) NULL"))

    if "mastery" in tables:
        _migrate_mastery_user_index(engine)
        _dedupe_anonymous_mastery(engine)

    if "users" in tables:
        _migrate_username_lower(engine)
        _migrate_user_roles(engine)

    _migrate_invite_codes(engine)
    _migrate_live_tables(engine)
    _migrate_live_batch(engine)


def _migrate_live_tables(engine: Engine) -> None:
    """课堂四张表（2026-10-25 课堂版 §B）：live_sessions / live_questions / live_answers / topic_visibility，
    不存在就建（checkfirst，幂等）。失败只记 warning。"""
    from .models import LiveAnswer, LiveQuestion, LiveSession, TopicVisibility

    for model in (LiveSession, LiveQuestion, LiveAnswer, TopicVisibility):
        try:
            model.__table__.create(engine, checkfirst=True)
        except Exception as e:  # noqa: BLE001 —— 迁移失败不阻塞启动
            log.warning("%s 建表失败（跳过）：%s: %s", model.__tablename__, type(e).__name__, e)


def _migrate_live_batch(engine: Engine) -> None:
    """live_questions.batch（2026-10-26 课前小测：一组 draft 一次发出）：缺列就补（幂等）。失败只记 warning。"""
    from sqlalchemy import inspect

    try:
        insp = inspect(engine)
        if "live_questions" in set(insp.get_table_names()) and "batch" not in {c["name"] for c in insp.get_columns("live_questions")}:
            with engine.begin() as conn:
                conn.execute(text("ALTER TABLE live_questions ADD COLUMN batch VARCHAR(32) NULL"))
    except Exception as e:  # noqa: BLE001 —— 迁移失败不阻塞启动
        log.warning("live_questions.batch 补列失败（跳过）：%s: %s", type(e).__name__, e)


def _migrate_invite_codes(engine: Engine) -> None:
    """invite_codes 表不存在就建（幂等）。失败只记 warning。"""
    from .models import InviteCode

    try:
        InviteCode.__table__.create(engine, checkfirst=True)
    except Exception as e:  # noqa: BLE001 —— 迁移失败不阻塞启动
        log.warning("invite_codes 建表失败（跳过）：%s: %s", type(e).__name__, e)


def _migrate_user_roles(engine: Engine) -> None:
    """补 users.role（默认 student）/ display_name / class_id 三列（幂等）。失败只记 warning。"""
    from sqlalchemy import inspect

    try:
        cols = {c["name"] for c in inspect(engine).get_columns("users")}
        adds = {
            "role": "ALTER TABLE users ADD COLUMN role VARCHAR(16) NOT NULL DEFAULT 'student'",
            "display_name": "ALTER TABLE users ADD COLUMN display_name VARCHAR(40) NULL",
            "class_id": "ALTER TABLE users ADD COLUMN class_id VARCHAR(32) NULL",
        }
        for name, ddl in adds.items():
            if name not in cols:
                with engine.begin() as conn:
                    conn.execute(text(ddl))
    except Exception as e:  # noqa: BLE001 —— 迁移失败不阻塞启动
        log.warning("users 角色 / 班级列迁移失败（跳过）：%s: %s", type(e).__name__, e)


def _migrate_username_lower(engine: Engine) -> None:
    """补 users.username_lower 列、回填（幂等：只填空值）、建唯一索引。失败只记 warning。"""
    from sqlalchemy import inspect

    insp = inspect(engine)
    try:
        if "username_lower" not in {c["name"] for c in insp.get_columns("users")}:
            with engine.begin() as conn:
                conn.execute(text("ALTER TABLE users ADD COLUMN username_lower VARCHAR(32) NULL"))
        with engine.begin() as conn:
            conn.execute(text("UPDATE users SET username_lower = LOWER(username) WHERE username_lower IS NULL"))
        if "ux_users_username_lower" not in {ix["name"] for ix in inspect(engine).get_indexes("users")}:
            with engine.begin() as conn:
                conn.execute(text("CREATE UNIQUE INDEX ux_users_username_lower ON users (username_lower)"))
    except Exception as e:  # noqa: BLE001 —— 迁移失败不阻塞启动（比如老库里已有只差大小写的重名账号）
        log.warning("users.username_lower 迁移失败（跳过）：%s: %s", type(e).__name__, e)


def _dedupe_anonymous_mastery(engine: Engine) -> None:
    """未登录掌握度同一 (pack, profile, topic) 多行时只留一行：分数高的，同分留 id 小的。"""
    try:
        with engine.begin() as conn:
            rows = conn.execute(
                text("SELECT id, pack_id, profile_id, topic_id, score FROM mastery WHERE user_id IS NULL")
            ).all()
            best: dict[tuple, tuple[float, int]] = {}
            for mid, pack_id, profile_id, topic_id, score in rows:
                key = (pack_id, profile_id, topic_id)
                cand = (float(score or 0.0), -int(mid))
                if key not in best or cand > best[key]:
                    best[key] = cand
            keep = {-v[1] for v in best.values()}
            drop = [int(r[0]) for r in rows if int(r[0]) not in keep]
            for mid in drop:
                conn.execute(text("DELETE FROM mastery WHERE id = :id"), {"id": mid})
        if drop:
            log.info("未登录掌握度去重：删除 %d 行重复记录", len(drop))
    except Exception as e:  # noqa: BLE001
        log.warning("未登录掌握度去重失败（跳过）：%s: %s", type(e).__name__, e)


OLD_MASTERY_INDEX = "ux_mastery_pack_profile_topic"
NEW_MASTERY_INDEX = "ux_mastery_user_pack_profile_topic"


def _migrate_mastery_user_index(engine: Engine) -> None:
    """mastery 唯一索引加上 user_id：先建新索引、建成了再删旧索引（新库 create_all 已建好，这里只可能删旧的）。

    MySQL 的 DDL 不在事务里、各自立即生效，先建后删保证任何时刻至少有一个唯一索引在；
    旧索引是 (pack, profile, topic) 的子集，数据不可能违反新索引。任何一步失败只记 warning、不阻塞启动
    （旧索引删不掉的后果：不同账号不能在同一知识点上各有一条掌握度，登录前后的单人使用不受影响）。
    """
    from sqlalchemy import inspect

    names = {ix["name"] for ix in inspect(engine).get_indexes("mastery")}
    try:
        if NEW_MASTERY_INDEX not in names:
            with engine.begin() as conn:
                conn.execute(
                    text(f"CREATE UNIQUE INDEX {NEW_MASTERY_INDEX} ON mastery (user_id, pack_id, profile_id, topic_id)")
                )
            names.add(NEW_MASTERY_INDEX)
        if OLD_MASTERY_INDEX in names:
            with engine.begin() as conn:
                drop = f"DROP INDEX {OLD_MASTERY_INDEX}" + (" ON mastery" if engine.dialect.name == "mysql" else "")
                conn.execute(text(drop))
    except Exception as e:  # noqa: BLE001 —— 迁移失败不阻塞启动
        log.warning("mastery 唯一索引迁移失败（跳过）：%s: %s", type(e).__name__, e)


def _migrate_mastery_profile(engine: Engine, insp) -> None:
    """给老 mastery 补 profile_id：旧记录归到最近一次相关学习事件的学段，唯一索引换成 (pack, profile, topic)。"""
    old_index = any(ix["name"] == "ux_mastery_pack_topic" for ix in insp.get_indexes("mastery"))
    with engine.begin() as conn:
        conn.execute(text("ALTER TABLE mastery ADD COLUMN profile_id VARCHAR(64) NOT NULL DEFAULT ''"))
        rows = conn.execute(text("SELECT id, pack_id, topic_id FROM mastery")).all()
        for mid, pack_id, topic_id in rows:
            prof = conn.execute(
                text(
                    "SELECT profile_id FROM learner_events WHERE pack_id=:p AND topic_id=:t "
                    "ORDER BY created_at DESC LIMIT 1"
                ),
                {"p": pack_id, "t": topic_id},
            ).scalar()
            conn.execute(text("UPDATE mastery SET profile_id=:pr WHERE id=:id"), {"pr": prof or "", "id": mid})
        if old_index:
            drop = "DROP INDEX ux_mastery_pack_topic ON mastery" if engine.dialect.name == "mysql" else "DROP INDEX ux_mastery_pack_topic"
            conn.execute(text(drop))
        conn.execute(text("CREATE UNIQUE INDEX ux_mastery_pack_profile_topic ON mastery (pack_id, profile_id, topic_id)"))


def get_session_factory() -> sessionmaker[Session]:
    global _SessionLocal
    if _SessionLocal is None:
        _SessionLocal = sessionmaker(bind=get_engine(), expire_on_commit=False)
    return _SessionLocal


async def get_db() -> AsyncGenerator[Session, None]:
    """FastAPI 依赖（每个请求一个 Session，接口与全局依赖 enforce_login 共用）。

    写成 async 生成器是为了让收尾的 db.close()（归还连接）在事件循环里跑：同步生成器的收尾要排队等线程池（默认 40 个），
    并发请求一多（课堂 80 个学生同时作答），40 个线程都卡在等连接、而占着连接的请求等不到线程去 close，
    就会死锁到连接池超时（QueuePool timeout 30 s，2026-10-25 live_smoke --students 80 实测）。
    Session 本身不绑线程，同步接口照常在线程池里用它。
    """
    db = get_session_factory()()
    try:
        yield db
    finally:
        db.close()


def reset_for_tests(url: str) -> None:
    """测试用：换成指定 URL（通常是 sqlite:///:memory:）并重建表。"""
    global _engine, _SessionLocal
    from sqlalchemy.pool import StaticPool

    _engine = create_engine(url, connect_args={"check_same_thread": False}, poolclass=StaticPool)
    _SessionLocal = sessionmaker(bind=_engine, expire_on_commit=False)
    Base.metadata.drop_all(_engine)
    Base.metadata.create_all(_engine)
