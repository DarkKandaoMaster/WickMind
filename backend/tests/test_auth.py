"""登录：注册 / 登录 / 登出 / me、密码哈希、按账号隔离会话与学习记录、注册时并入本机未登录数据、索引迁移。"""

from __future__ import annotations

from app.auth.passwords import hash_password, verify_password
from app.auth.service import COOKIE_NAME

TOPIC = "ai-can-cannot"  # p2 学段里有的知识点


def _register(client, username="小明", password="secret123"):
    return client.post("/api/auth/register", json={"username": username, "password": password})


def _login(client, username="小明", password="secret123"):
    return client.post("/api/auth/login", json={"username": username, "password": password})


def _me(client):
    return client.get("/api/auth/me").json()["user"]


def _session_ids(client) -> set[str]:
    return {it["id"] for it in client.get("/api/sessions").json()["items"]}


def _free_session_with_message(client, text="什么是人工智能") -> str:
    sid = client.post("/api/sessions", json={"profile_id": "p2"}).json()["id"]
    r = client.post("/api/chat", json={"session_id": sid, "text": text})
    assert r.status_code == 200
    return sid


def _quiz(client, sid, correct=3, total=4):
    r = client.post(
        "/api/learner/events",
        json={"session_id": sid, "kind": "quiz_result", "topic_id": TOPIC, "payload": {"correct": correct, "total": total}},
    )
    assert r.status_code == 200, r.text
    return r.json()


# ---------------------------------------------------------------- 密码
def test_password_hash_roundtrip():
    h = hash_password("secret123")
    algo, salt, digest = h.split("$")
    assert algo == "scrypt" and len(salt) == 32 and len(digest) == 64
    assert verify_password("secret123", h)
    assert not verify_password("secret124", h)
    assert hash_password("secret123") != h  # 随机盐
    assert not verify_password("x", "garbage") and not verify_password("x", "md5$aa$bb")


# ---------------------------------------------------------------- 注册 / 登录 / 登出
def test_register_sets_cookie_and_me(client):
    assert _me(client) is None
    r = _register(client)
    assert r.status_code == 200
    user = r.json()["user"]
    assert user["username"] == "小明" and user["profile_id"] is None and user["id"]
    sc = r.headers["set-cookie"]
    assert sc.startswith(f"{COOKIE_NAME}=")
    low = sc.lower()
    assert "httponly" in low and "samesite=lax" in low and "path=/" in low and "max-age=2592000" in low
    assert "secure" not in low
    assert _me(client) == user


def test_register_duplicate_409(client):
    assert _register(client, "Alice").status_code == 200
    client.post("/api/auth/logout")
    assert _register(client, "Alice", "another1").status_code == 409
    assert _register(client, "alice", "another1").status_code == 409  # 不区分大小写


def test_register_validation_422(client):
    for name in ["a", "x" * 21, "有 空格", "bad-name", "emoji😀", ""]:
        assert _register(client, name).status_code == 422, name
    assert _register(client, "ok_name", "12345").status_code == 422
    assert client.post("/api/auth/register", json={"username": "ok_name"}).status_code == 422
    assert _register(client, "张三_01", "123456").status_code == 200


def test_login_and_wrong_password(client):
    _register(client)
    client.post("/api/auth/logout")
    assert _me(client) is None
    assert _login(client, password="wrongpass").status_code == 401
    assert _login(client, username="没有这个人").status_code == 401
    r = _login(client)
    assert r.status_code == 200 and r.json()["user"]["username"] == "小明"
    assert COOKIE_NAME in r.headers["set-cookie"]
    assert _me(client)["username"] == "小明"


def test_logout_revokes_token(client):
    _register(client)
    token = client.cookies.get(COOKIE_NAME)
    assert token
    r = client.post("/api/auth/logout")
    assert r.status_code == 200
    assert COOKIE_NAME in r.headers["set-cookie"]  # 删 cookie
    assert _me(client) is None
    # 旧 cookie 被人留着也不能再用
    client.cookies.set(COOKIE_NAME, token)
    assert _me(client) is None
    client.cookies.clear()
    client.cookies.set(COOKIE_NAME, "not-a-real-token")
    assert _me(client) is None


def test_expired_token_is_anonymous(client):
    from datetime import datetime, timedelta, timezone

    from sqlalchemy import update

    from app.db import base as dbbase
    from app.db.models import AuthToken

    _register(client)
    with dbbase.get_session_factory()() as db:
        db.execute(update(AuthToken).values(expires_at=datetime(2020, 1, 1)))
        db.commit()
    assert _me(client) is None
    # 再登录时过期令牌被清掉，只剩新的
    _login(client)
    with dbbase.get_session_factory()() as db:
        rows = db.query(AuthToken).all()
        assert len(rows) == 1 and rows[0].expires_at > datetime.now(timezone.utc).replace(tzinfo=None) + timedelta(days=29)


def test_patch_me_profile(client):
    assert client.patch("/api/auth/me", json={"profile_id": "p3"}).status_code == 401
    _register(client)
    r = client.patch("/api/auth/me", json={"profile_id": "p3"})
    assert r.status_code == 200 and r.json()["user"]["profile_id"] == "p3"
    assert _me(client)["profile_id"] == "p3"
    assert client.patch("/api/auth/me", json={"profile_id": "nope"}).status_code == 400
    client.post("/api/auth/logout")
    _login(client)
    assert _me(client)["profile_id"] == "p3"


# ---------------------------------------------------------------- 隔离与并入
def test_isolation_and_merge_on_register(client, fake_llm):
    # 匿名：两个会话 + 学习记录
    s1 = _free_session_with_message(client, "什么是人工智能")
    s2 = _free_session_with_message(client, "机器学习是什么")
    _quiz(client, s1)
    assert _session_ids(client) == {s1, s2}
    assert len(client.get("/api/learner/mastery").json()) == 1

    # 注册 A：未登录数据并入 A
    a = _register(client, "账号A").json()["user"]
    assert _session_ids(client) == {s1, s2}
    ms = client.get("/api/learner/mastery").json()
    assert [m["topic_id"] for m in ms] == [TOPIC]
    assert len(client.get("/api/learner/events").json()) == 1
    assert client.get("/api/learner/overview", params={"profile_id": "p2"}).status_code == 200

    # 登出：本机未登录数据已经空了
    client.post("/api/auth/logout")
    assert _session_ids(client) == set()
    assert client.get("/api/learner/mastery").json() == []
    assert client.get("/api/learner/events").json() == []
    assert client.get(f"/api/sessions/{s1}").status_code == 404

    # 注册 B：什么都没有
    _register(client, "账号B")
    assert _session_ids(client) == set()
    assert client.get("/api/learner/mastery").json() == []
    b1 = _free_session_with_message(client, "B 的问题")
    _quiz(client, b1, correct=1, total=4)
    assert _session_ids(client) == {b1}

    # A 登录：看不到 B 的会话；B 的会话 id 一律 404（详情 / 改名 / 删除 / 对话 / 记事件）
    client.post("/api/auth/logout")
    assert _login(client, "账号A").json()["user"]["id"] == a["id"]
    assert _session_ids(client) == {s1, s2}
    assert client.get(f"/api/sessions/{b1}").status_code == 404
    assert client.patch(f"/api/sessions/{b1}", json={"title": "x"}).status_code == 404
    assert client.delete(f"/api/sessions/{b1}").status_code == 404
    assert client.post("/api/chat", json={"session_id": b1, "text": "hi"}).status_code == 404
    assert client.post("/api/learner/events", json={"session_id": b1, "kind": "code_run"}).status_code == 404
    # 各自的掌握度互不影响（同一知识点两个账号各一条）
    ma = client.get("/api/learner/mastery").json()
    assert len(ma) == 1 and ma[0]["score"] == 0.375  # 3/4 × 0.5

    # 匿名看不到任何账号的数据
    client.post("/api/auth/logout")
    assert _session_ids(client) == set()
    assert client.get(f"/api/sessions/{s1}").status_code == 404
    m = client.get("/api/learner/map", params={"profile_id": "p2"}).json()
    assert m["totals"]["mastered"] == 0 and m["totals"]["learning"] == 0 and m["recent"] == []


def test_new_anonymous_session_after_logout_is_anonymous(client, fake_llm):
    _register(client, "账号A")
    client.post("/api/auth/logout")
    sid = _free_session_with_message(client)
    assert _session_ids(client) == {sid}
    _login(client, "账号A")
    assert sid not in _session_ids(client)  # 登录不并入，只有注册并入


def test_lesson_session_idempotent_per_user(client):
    _register(client, "账号A")
    a1 = client.post("/api/sessions", json={"profile_id": "p2", "topic_id": TOPIC}).json()
    a2 = client.post("/api/sessions", json={"profile_id": "p2", "topic_id": TOPIC}).json()
    assert a1["id"] == a2["id"]
    client.post("/api/auth/logout")

    _register(client, "账号B")
    b1 = client.post("/api/sessions", json={"profile_id": "p2", "topic_id": TOPIC}).json()
    b2 = client.post("/api/sessions", json={"profile_id": "p2", "topic_id": TOPIC}).json()
    assert b1["id"] == b2["id"] != a1["id"]
    client.post("/api/auth/logout")

    anon = client.post("/api/sessions", json={"profile_id": "p2", "topic_id": TOPIC}).json()
    assert anon["id"] not in {a1["id"], b1["id"]}


def test_lesson_hint_and_overview_scoped_to_user(client, fake_llm):
    """上课会话里的练习只算到本账号：B 的首页三卡没有 A 在上的课。"""
    _register(client, "账号A")
    s = client.post("/api/sessions", json={"profile_id": "p2", "topic_id": TOPIC}).json()
    _quiz(client, s["id"], correct=1, total=4)
    ov = client.get("/api/learner/overview", params={"profile_id": "p2"}).json()
    assert ov["cards"]["continue"]["session_id"] == s["id"]
    client.post("/api/auth/logout")

    _register(client, "账号B")
    ov = client.get("/api/learner/overview", params={"profile_id": "p2"}).json()
    assert ov["cards"]["continue"] is None
    assert all(c is None or c["session_id"] is None for c in ov["cards"].values())


# ---------------------------------------------------------------- 迁移
def test_migrate_mastery_unique_index(tmp_path):
    """老库的 (pack, profile, topic) 唯一索引换成 (user, pack, profile, topic)，可重复跑；users / auth_tokens 自动建表。"""
    from sqlalchemy import create_engine, inspect, text

    from app.db import base

    url = f"sqlite:///{(tmp_path / 'old.db').as_posix()}"
    eng = create_engine(url)
    with eng.begin() as c:
        c.execute(text(
            "CREATE TABLE mastery (id INTEGER PRIMARY KEY, user_id VARCHAR(64), pack_id VARCHAR(64), profile_id VARCHAR(64) NOT NULL DEFAULT '', "
            "topic_id VARCHAR(64), score FLOAT, attempts INTEGER, updated_at DATETIME)"
        ))
        c.execute(text("CREATE UNIQUE INDEX ux_mastery_pack_profile_topic ON mastery (pack_id, profile_id, topic_id)"))
        c.execute(text("INSERT INTO mastery VALUES (1, NULL, 'k12-ai', 'p2', 'sorting', 0.4, 2, '2026-09-20 00:00:00')"))
    base.Base.metadata.create_all(eng)
    base._migrate(eng)
    base._migrate(eng)
    insp = inspect(eng)
    names = {ix["name"] for ix in insp.get_indexes("mastery")}
    assert "ux_mastery_pack_profile_topic" not in names and "ux_mastery_user_pack_profile_topic" in names
    assert {"users", "auth_tokens"} <= set(insp.get_table_names())
    with eng.begin() as c:  # 另一个账号在同一知识点上可以有自己的一条
        c.execute(text("INSERT INTO mastery VALUES (2, 'u1', 'k12-ai', 'p2', 'sorting', 0.9, 1, '2026-09-20 00:00:00')"))
    eng.dispose()


def test_merge_anonymous_mastery_keeps_higher_score(client):
    """并入时同一 (pack, profile, topic) 冲突取分数高者；会话的 updated_at 不因并入改变。"""
    from datetime import datetime

    from app.auth.service import merge_anonymous_data
    from app.db import base as dbbase
    from app.db.models import ChatSession, Mastery

    t0 = datetime(2026, 9, 1, 8, 0, 0)
    with dbbase.get_session_factory()() as db:
        db.add_all([
            Mastery(user_id="u1", pack_id="k12-ai", profile_id="p2", topic_id="a", score=0.3, attempts=1),
            Mastery(user_id=None, pack_id="k12-ai", profile_id="p2", topic_id="a", score=0.8, attempts=2),
            Mastery(user_id="u1", pack_id="k12-ai", profile_id="p2", topic_id="b", score=0.9, attempts=1),
            Mastery(user_id=None, pack_id="k12-ai", profile_id="p2", topic_id="b", score=0.2, attempts=5),
            Mastery(user_id=None, pack_id="k12-ai", profile_id="p2", topic_id="c", score=0.5, attempts=1),
            ChatSession(id="s-anon", pack_id="k12-ai", profile_id="p2", created_at=t0, updated_at=t0),
        ])
        db.commit()
        merge_anonymous_data(db, "u1")
        db.commit()
        rows = {m.topic_id: (m.user_id, m.score) for m in db.query(Mastery).all()}
        assert rows == {"a": ("u1", 0.8), "b": ("u1", 0.9), "c": ("u1", 0.5)}
        s = db.get(ChatSession, "s-anon")
        db.refresh(s)
        assert s.user_id == "u1" and s.updated_at == t0
