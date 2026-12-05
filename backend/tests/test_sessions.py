"""会话列表（游标分页 + 过滤空会话）、重命名、删除、以及建表迁移。"""

from __future__ import annotations

from datetime import datetime, timedelta

from sqlalchemy import create_engine, text

from app.db import base as dbbase
from app.db.models import ChatSession, Message


def _db():
    return dbbase.get_session_factory()()


def _seed(pack_id: str, n: int, user_id: str) -> list[str]:
    """建 n 个会话（各带一条真实用户消息），updated_at 依次递增；返回按新到旧排好的 id。"""
    base = datetime(2026, 9, 1, 12, 0, 0)
    ids: list[str] = []
    with _db() as db:
        for i in range(n):
            s = ChatSession(user_id=user_id, pack_id=pack_id, profile_id="undergrad", title=f"会话{i}")
            s.created_at = base + timedelta(minutes=i)
            s.updated_at = base + timedelta(minutes=i)
            db.add(s)
            db.flush()
            db.add(Message(session_id=s.id, seq=1, role="user", content=f"问题{i}"))
            ids.append(s.id)
        db.commit()
    return list(reversed(ids))  # updated_at DESC


def _pack_id(client) -> str:
    return client.get("/api/pack").json()["id"]


def test_sessions_pagination(client):
    want = _seed(_pack_id(client), 5, client.user_id)

    got: list[str] = []
    cursor = None
    pages = 0
    while True:
        params = {"limit": 2}
        if cursor:
            params["cursor"] = cursor
        data = client.get("/api/sessions", params=params).json()
        pages += 1
        got += [it["id"] for it in data["items"]]
        cursor = data["next_cursor"]
        if not cursor:
            break
        assert pages < 10  # 防死循环

    assert pages == 3
    assert got == want
    assert cursor is None


def test_sessions_bad_cursor(client):
    _seed(_pack_id(client), 2, client.user_id)
    assert client.get("/api/sessions", params={"cursor": "这不是游标!!"}).status_code == 400
    assert client.get("/api/sessions", params={"cursor": "YWJj"}).status_code == 400


def test_sessions_limit_clamped(client):
    _seed(_pack_id(client), 3, client.user_id)
    data = client.get("/api/sessions", params={"limit": 999}).json()
    assert len(data["items"]) == 3 and data["next_cursor"] is None


def test_kickoff_only_session_hidden(client, fake_llm):
    pid = client.get("/api/pack").json()["default_profile"]
    s = client.post("/api/sessions", json={"profile_id": pid}).json()

    # 刚建的空会话不在列表里
    assert client.get("/api/sessions").json()["items"] == []

    # 只做过开场（user 消息 = KICKOFF_MARKER）依然不在列表里
    client.post("/api/chat", json={"session_id": s["id"], "text": None})
    assert client.get("/api/sessions").json()["items"] == []

    # 发了真实用户消息才出现
    client.post("/api/chat", json={"session_id": s["id"], "text": "什么是排序？"})
    assert [it["id"] for it in client.get("/api/sessions").json()["items"]] == [s["id"]]


def test_sessions_filter_free_and_profile(client):
    """kind=free 只列自由提问会话；profile_id 传了才按学段过滤。"""
    pack_id = _pack_id(client)
    free_ids = _seed(pack_id, 2, client.user_id)  # profile undergrad
    with _db() as db:
        lesson = ChatSession(user_id=client.user_id, pack_id=pack_id, profile_id="undergrad", title="上课", topic_id="tree-basics")
        other = ChatSession(user_id=client.user_id, pack_id=pack_id, profile_id="other", title="别的学段")
        db.add_all([lesson, other])
        db.flush()
        db.add(Message(session_id=lesson.id, seq=1, role="assistant", content="开场"))
        db.add(Message(session_id=other.id, seq=1, role="user", content="问题"))
        db.commit()
        lesson_id, other_id = lesson.id, other.id

    def ids(**params):
        return {it["id"] for it in client.get("/api/sessions", params=params).json()["items"]}

    assert ids() == {*free_ids, lesson_id, other_id}
    assert ids(kind="free") == {*free_ids, other_id}
    assert ids(kind="free", profile_id="undergrad") == set(free_ids)
    assert ids(profile_id="undergrad") == {*free_ids, lesson_id}


def test_chat_bumps_session_updated_at(client, fake_llm):
    """聊一轮要把会话顶到列表最前（updated_at = 最近活动时间）。"""
    pid = client.get("/api/pack").json()["default_profile"]
    a = client.post("/api/sessions", json={"profile_id": pid}).json()["id"]
    b = client.post("/api/sessions", json={"profile_id": pid}).json()["id"]
    for sid, q in ((a, "什么是队列？"), (b, "什么是栈？")):
        client.post("/api/chat", json={"session_id": sid, "text": q})

    # DateTime 只有秒精度，两次请求可能落在同一秒 → 直接把 A 拨早，保证初始顺序是 B, A
    old = datetime(2026, 9, 1, 12, 0, 0)
    with _db() as db:
        db.query(ChatSession).filter(ChatSession.id == a).update({ChatSession.updated_at: old})
        db.commit()
    assert [it["id"] for it in client.get("/api/sessions").json()["items"]] == [b, a]
    before = client.get(f"/api/sessions/{a}").json()["updated_at"]

    client.post("/api/chat", json={"session_id": a, "text": "那出队是什么意思？"})

    after = client.get(f"/api/sessions/{a}").json()["updated_at"]
    assert after > before
    assert [it["id"] for it in client.get("/api/sessions").json()["items"]] == [a, b]
    with _db() as db:
        assert db.get(ChatSession, a).updated_at > old


def test_rename_session(client):
    sid = _seed(_pack_id(client), 1, client.user_id)[0]
    before = client.get(f"/api/sessions/{sid}").json()["updated_at"]

    out = client.patch(f"/api/sessions/{sid}", json={"title": "  冒泡排序  "})
    assert out.status_code == 200
    assert out.json()["title"] == "冒泡排序"
    # 改名不应把会话顶到列表最前
    assert out.json()["updated_at"] == before
    assert client.get(f"/api/sessions/{sid}").json()["updated_at"] == before
    assert client.get("/api/sessions").json()["items"][0]["title"] == "冒泡排序"

    assert client.patch(f"/api/sessions/{sid}", json={"title": "   "}).status_code == 400
    assert client.patch(f"/api/sessions/{sid}", json={"title": ""}).status_code == 400
    assert client.patch("/api/sessions/missing", json={"title": "x"}).status_code == 404

    # 超长标题截到 200 字
    long = client.patch(f"/api/sessions/{sid}", json={"title": "长" * 300}).json()
    assert len(long["title"]) == 200


def test_delete_session_removes_messages(client):
    sid = _seed(_pack_id(client), 2, client.user_id)[0]
    with _db() as db:
        assert db.query(Message).filter(Message.session_id == sid).count() == 1

    assert client.delete(f"/api/sessions/{sid}").json() == {"ok": True}
    assert client.get(f"/api/sessions/{sid}").status_code == 404
    assert client.delete(f"/api/sessions/{sid}").status_code == 404

    with _db() as db:
        assert db.query(Message).filter(Message.session_id == sid).count() == 0
        assert db.get(ChatSession, sid) is None
    assert sid not in [it["id"] for it in client.get("/api/sessions").json()["items"]]


def test_migrate_adds_user_id(tmp_path):
    """老结构（没有 user_id）的库跑 _migrate 后三张表都补上 user_id，且可重复跑。"""
    engine = create_engine(f"sqlite:///{(tmp_path / 'old.db').as_posix()}")
    with engine.begin() as conn:
        conn.execute(text("CREATE TABLE chat_sessions (id VARCHAR(32) PRIMARY KEY, pack_id VARCHAR(64))"))
        conn.execute(text("CREATE TABLE learner_events (id VARCHAR(32) PRIMARY KEY, pack_id VARCHAR(64), profile_id VARCHAR(64), topic_id VARCHAR(64), created_at DATETIME)"))
        # 老 mastery：没有 profile_id，也没有 user_id
        conn.execute(text("CREATE TABLE mastery (id INTEGER PRIMARY KEY, pack_id VARCHAR(64), topic_id VARCHAR(64), score FLOAT, attempts INTEGER, updated_at DATETIME)"))
        conn.execute(text("CREATE UNIQUE INDEX ux_mastery_pack_topic ON mastery (pack_id, topic_id)"))
        conn.execute(text("INSERT INTO mastery (pack_id, topic_id, score, attempts) VALUES ('mini-ds', 't1', 0.5, 2)"))
        conn.execute(
            text(
                "INSERT INTO learner_events (id, pack_id, profile_id, topic_id, created_at) "
                "VALUES ('e1', 'mini-ds', 'undergrad', 't1', '2026-09-01 10:00:00')"
            )
        )

    def cols(table: str) -> set[str]:
        with engine.connect() as conn:
            return {r[1] for r in conn.execute(text(f"PRAGMA table_info({table})"))}

    dbbase._migrate(engine)
    for table in ("chat_sessions", "learner_events", "mastery"):
        assert "user_id" in cols(table), table
    assert "profile_id" in cols("mastery")
    with engine.connect() as conn:
        assert conn.execute(text("SELECT profile_id FROM mastery")).scalar() == "undergrad"

    dbbase._migrate(engine)  # 幂等：再跑一次不报错
    assert "user_id" in cols("mastery")
    engine.dispose()


def test_migrate_adds_voice_to_old_messages_table(tmp_path):
    """老结构（messages 没有 voice 列）跑 _migrate 后能补上，且可重复跑。"""
    engine = create_engine(f"sqlite:///{(tmp_path / 'old_voice.db').as_posix()}")
    with engine.begin() as conn:
        conn.execute(text("CREATE TABLE chat_sessions (id VARCHAR(32) PRIMARY KEY, pack_id VARCHAR(64))"))
        conn.execute(
            text(
                "CREATE TABLE messages (id VARCHAR(32) PRIMARY KEY, session_id VARCHAR(32), seq INTEGER, "
                "role VARCHAR(16), content TEXT, created_at DATETIME)"
            )
        )
        conn.execute(
            text("INSERT INTO messages (id, session_id, seq, role, content) VALUES ('m1', 's1', 0, 'user', 'hi')")
        )

    def cols(table: str) -> set[str]:
        with engine.connect() as conn:
            return {r[1] for r in conn.execute(text(f"PRAGMA table_info({table})"))}

    assert "voice" not in cols("messages")
    dbbase._migrate(engine)
    assert "voice" in cols("messages")
    with engine.connect() as conn:
        assert conn.execute(text("SELECT voice FROM messages WHERE id='m1'")).scalar() in (None, 0)

    dbbase._migrate(engine)  # 幂等：再跑一次不报错
    assert "voice" in cols("messages")
    engine.dispose()
