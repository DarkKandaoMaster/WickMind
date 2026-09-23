"""数据库连接与初始化。

启动时自动建库（MySQL）和建表；DATABASE_URL 为空时退回 data/wickmind.db（SQLite），
方便测试和没有 MySQL 的机器。
"""

from __future__ import annotations

import logging
from collections.abc import Generator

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
        kwargs = {"pool_pre_ping": True}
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
    users / auth_tokens 是新表，create_all 直接建。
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


OLD_MASTERY_INDEX = "ux_mastery_pack_profile_topic"
NEW_MASTERY_INDEX = "ux_mastery_user_pack_profile_topic"


def _migrate_mastery_user_index(engine: Engine) -> None:
    """mastery 唯一索引加上 user_id：先删旧索引再建新索引（新库 create_all 已建好，这里什么都不做）。

    旧索引是 (pack, profile, topic) 的子集，数据不可能违反新索引；任何一步失败只记 warning、不阻塞启动
    （旧索引删不掉的后果：不同账号不能在同一知识点上各有一条掌握度，登录前后的单人使用不受影响）。
    """
    from sqlalchemy import inspect

    names = {ix["name"] for ix in inspect(engine).get_indexes("mastery")}
    try:
        with engine.begin() as conn:
            if OLD_MASTERY_INDEX in names:
                drop = f"DROP INDEX {OLD_MASTERY_INDEX}" + (" ON mastery" if engine.dialect.name == "mysql" else "")
                conn.execute(text(drop))
            if NEW_MASTERY_INDEX not in names:
                conn.execute(
                    text(f"CREATE UNIQUE INDEX {NEW_MASTERY_INDEX} ON mastery (user_id, pack_id, profile_id, topic_id)")
                )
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


def get_db() -> Generator[Session, None, None]:
    """FastAPI 依赖。"""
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
