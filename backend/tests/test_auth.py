"""登录：注册（邀请码）/ 登录 / 登出 / me、密码哈希、按账号隔离会话与学习记录、老库匿名数据不可见、索引迁移。

阶段三强制登录：用 anon_client（未登录）测注册 / 登录；未登录访问业务接口 401。邀请码本身的用例在 test_invites.py。
"""

from __future__ import annotations

from app.auth.passwords import hash_password, verify_password
from app.auth.service import COOKIE_NAME
from tests import authutil

TOPIC = "traversal-recursive"  # 小课程包 mini-ds 里的知识点


def _register(client, username="小明", password="secret123"):
    return authutil.register(client, username, password)


def _login(client, username="小明", password="secret123"):
    return client.post("/api/auth/login", json={"username": username, "password": password})


def _me(client):
    """当前用户；未登录（401）返回 None。"""
    r = client.get("/api/auth/me")
    if r.status_code == 401:
        return None
    assert r.status_code == 200, r.text
    return r.json()["user"]


def _session_ids(client) -> set[str]:
    return {it["id"] for it in client.get("/api/sessions").json()["items"]}


def _free_session_with_message(client, text="什么是人工智能") -> str:
    sid = client.post("/api/sessions", json={"profile_id": "undergrad"}).json()["id"]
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
def test_register_sets_cookie_and_me(anon_client):
    assert _me(anon_client) is None
    r = _register(anon_client)
    assert r.status_code == 200
    user = r.json()["user"]
    assert user["username"] == "小明" and user["profile_id"] is None and user["id"]
    assert user["display_name"] == authutil.DEFAULT_NAME and user["role"] == "student"
    sc = r.headers["set-cookie"]
    assert sc.startswith(f"{COOKIE_NAME}=")
    low = sc.lower()
    assert "httponly" in low and "samesite=lax" in low and "path=/" in low and "max-age=2592000" in low
    assert "secure" not in low
    assert _me(anon_client) == user


def test_register_duplicate_409(anon_client):
    assert _register(anon_client, "Alice").status_code == 200
    anon_client.post("/api/auth/logout")
    assert _register(anon_client, "Alice", "another1").status_code == 409
    assert _register(anon_client, "alice", "another1").status_code == 409  # 不区分大小写


def test_register_validation_422(anon_client):
    for name in ["a", "x" * 21, "有 空格", "bad-name", "emoji😀", ""]:
        assert _register(anon_client, name).status_code == 422, name
    assert _register(anon_client, "ok_name", "12345").status_code == 422
    assert anon_client.post("/api/auth/register", json={"username": "ok_name"}).status_code == 422
    code = authutil.make_invite()
    base = {"username": "ok_name", "password": "123456"}
    assert anon_client.post("/api/auth/register", json={**base, "invite_code": code}).status_code == 422  # 缺姓名
    assert anon_client.post("/api/auth/register", json={**base, "display_name": "张三"}).status_code == 422  # 缺邀请码
    assert anon_client.post("/api/auth/register", json={**base, "display_name": " ", "invite_code": code}).status_code == 422
    assert _register(anon_client, "张三_01", "123456").status_code == 200


def test_login_and_wrong_password(anon_client):
    _register(anon_client)
    anon_client.post("/api/auth/logout")
    assert _me(anon_client) is None
    assert _login(anon_client, password="wrongpass").status_code == 401
    assert _login(anon_client, username="没有这个人").status_code == 401
    r = _login(anon_client)
    assert r.status_code == 200 and r.json()["user"]["username"] == "小明"
    assert COOKIE_NAME in r.headers["set-cookie"]
    assert _me(anon_client)["username"] == "小明"


def test_logout_revokes_token(anon_client):
    _register(anon_client)
    token = anon_client.cookies.get(COOKIE_NAME)
    assert token
    r = anon_client.post("/api/auth/logout")
    assert r.status_code == 200
    assert COOKIE_NAME in r.headers["set-cookie"]  # 删 cookie
    assert _me(anon_client) is None
    # 旧 cookie 被人留着也不能再用
    anon_client.cookies.set(COOKIE_NAME, token)
    assert _me(anon_client) is None
    anon_client.cookies.clear()
    anon_client.cookies.set(COOKIE_NAME, "not-a-real-token")
    assert _me(anon_client) is None


def test_expired_token_is_anonymous(anon_client):
    from datetime import datetime, timedelta, timezone

    from sqlalchemy import update

    from app.db import base as dbbase
    from app.db.models import AuthToken

    _register(anon_client)
    with dbbase.get_session_factory()() as db:
        db.execute(update(AuthToken).values(expires_at=datetime(2020, 1, 1)))
        db.commit()
    assert _me(anon_client) is None
    # 再登录时过期令牌被清掉，只剩新的
    _login(anon_client)
    with dbbase.get_session_factory()() as db:
        rows = db.query(AuthToken).all()
        assert len(rows) == 1 and rows[0].expires_at > datetime.now(timezone.utc).replace(tzinfo=None) + timedelta(days=29)


def test_patch_me_profile(anon_client):
    assert anon_client.patch("/api/auth/me", json={"profile_id": "undergrad"}).status_code == 401
    assert anon_client.get("/api/auth/me").json() == {"detail": "请先登录"}
    _register(anon_client)
    r = anon_client.patch("/api/auth/me", json={"profile_id": "undergrad"})
    assert r.status_code == 200 and r.json()["user"]["profile_id"] == "undergrad"
    assert _me(anon_client)["profile_id"] == "undergrad"
    assert anon_client.patch("/api/auth/me", json={"profile_id": "nope"}).status_code == 400
    anon_client.post("/api/auth/logout")
    _login(anon_client)
    assert _me(anon_client)["profile_id"] == "undergrad"


# ---------------------------------------------------------------- 隔离
def test_isolation_between_accounts(anon_client, fake_llm):
    client = anon_client
    # 未登录：业务接口一律 401
    assert client.get("/api/sessions").status_code == 401
    assert client.post("/api/sessions", json={}).status_code == 401
    assert client.get("/api/learner/mastery").status_code == 401

    a = _register(client, "账号A").json()["user"]
    s1 = _free_session_with_message(client, "什么是人工智能")
    s2 = _free_session_with_message(client, "机器学习是什么")
    _quiz(client, s1)
    assert _session_ids(client) == {s1, s2}
    assert [m["topic_id"] for m in client.get("/api/learner/mastery").json()] == [TOPIC]
    assert len(client.get("/api/learner/events").json()) == 1

    # 登出：401，不再有"本机未登录数据"
    client.post("/api/auth/logout")
    assert client.get("/api/sessions").status_code == 401
    assert client.get(f"/api/sessions/{s1}").status_code == 401

    # 注册 B：什么都没有（不并入任何数据）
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


def test_old_anonymous_data_invisible(client):
    """老库里 user_id 为 NULL 的匿名会话 / 事件 / 掌握度：保留在库里，但任何账号都看不到、也不会被并入。"""
    from app.db import base as dbbase
    from app.db.models import ChatSession, LearnerEvent, Mastery, Message

    with dbbase.get_session_factory()() as db:
        db.add(ChatSession(id="s-anon", user_id=None, pack_id="mini-ds", profile_id="undergrad", title="老会话"))
        db.add(Message(session_id="s-anon", seq=1, role="user", content="以前匿名问的"))
        db.add(LearnerEvent(user_id=None, pack_id="mini-ds", profile_id="undergrad", kind="quiz_result", topic_id=TOPIC,
                            payload={"correct": 1, "total": 1}))
        db.add(Mastery(user_id=None, pack_id="mini-ds", profile_id="undergrad", topic_id=TOPIC, score=0.9, attempts=1))
        db.commit()
    assert _session_ids(client) == set()
    assert client.get("/api/sessions/s-anon").status_code == 404
    assert client.get("/api/learner/mastery").json() == []
    assert client.get("/api/learner/events").json() == []
    m = client.get("/api/learner/map").json()
    assert m["totals"]["mastered"] == 0 and m["recent"] == []
    # 新注册的账号也不并入
    authutil.register_ok(client, "新同学")
    assert _session_ids(client) == set() and client.get("/api/learner/mastery").json() == []
    with dbbase.get_session_factory()() as db:
        assert db.get(ChatSession, "s-anon").user_id is None  # 不删、不改


def test_lesson_session_idempotent_per_user(anon_client):
    _register(anon_client, "账号A")
    a1 = anon_client.post("/api/sessions", json={"profile_id": "undergrad", "topic_id": TOPIC}).json()
    a2 = anon_client.post("/api/sessions", json={"profile_id": "undergrad", "topic_id": TOPIC}).json()
    assert a1["id"] == a2["id"]
    anon_client.post("/api/auth/logout")

    _register(anon_client, "账号B")
    b1 = anon_client.post("/api/sessions", json={"profile_id": "undergrad", "topic_id": TOPIC}).json()
    b2 = anon_client.post("/api/sessions", json={"profile_id": "undergrad", "topic_id": TOPIC}).json()
    assert b1["id"] == b2["id"] != a1["id"]
    anon_client.post("/api/auth/logout")
    assert anon_client.post("/api/sessions", json={"profile_id": "undergrad", "topic_id": TOPIC}).status_code == 401


def test_lesson_hint_and_overview_scoped_to_user(anon_client, fake_llm):
    """上课会话里的练习只算到本账号：B 的首页三卡没有 A 在上的课。"""
    _register(anon_client, "账号A")
    s = anon_client.post("/api/sessions", json={"profile_id": "undergrad", "topic_id": TOPIC}).json()
    _quiz(anon_client, s["id"], correct=1, total=4)
    ov = anon_client.get("/api/learner/overview", params={"profile_id": "undergrad"}).json()
    assert ov["cards"]["continue"]["session_id"] == s["id"]
    anon_client.post("/api/auth/logout")

    _register(anon_client, "账号B")
    ov = anon_client.get("/api/learner/overview", params={"profile_id": "undergrad"}).json()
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
        c.execute(text("INSERT INTO mastery VALUES (1, NULL, 'mini-ds', 'undergrad', 'sorting', 0.4, 2, '2026-09-20 00:00:00')"))
    base.Base.metadata.create_all(eng)
    base._migrate(eng)
    base._migrate(eng)
    insp = inspect(eng)
    names = {ix["name"] for ix in insp.get_indexes("mastery")}
    assert "ux_mastery_pack_profile_topic" not in names and "ux_mastery_user_pack_profile_topic" in names
    assert {"users", "auth_tokens"} <= set(insp.get_table_names())
    with eng.begin() as c:  # 另一个账号在同一知识点上可以有自己的一条
        c.execute(text("INSERT INTO mastery VALUES (2, 'u1', 'mini-ds', 'undergrad', 'sorting', 0.9, 1, '2026-09-20 00:00:00')"))
    eng.dispose()


# ---------------------------------------------------------------- 审查修复（2026-09-24）
def _file_db(monkeypatch, tmp_path, name):
    """并发用例换成文件库（内存库 StaticPool 是单连接，复现不了真实并发）。"""
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker

    from app.db import base as dbbase
    from app.db.models import Base

    eng = create_engine(f"sqlite:///{(tmp_path / name).as_posix()}", connect_args={"check_same_thread": False, "timeout": 10})
    Base.metadata.create_all(eng)
    monkeypatch.setattr(dbbase, "_engine", eng)
    monkeypatch.setattr(dbbase, "_SessionLocal", sessionmaker(bind=eng, expire_on_commit=False))
    return eng


def test_logged_in_first_event_race_retries(anon_client, monkeypatch, tmp_path):
    """登录用户两个并发的首个事件：一个撞唯一索引 → 回滚重查再更新；都 200，只有一行，两次都算上。"""
    import threading
    import time

    from app.db import base as dbbase
    from app.db.models import LearnerEvent, Mastery
    from app.learner import service

    eng = _file_db(monkeypatch, tmp_path, "race.db")
    assert _register(anon_client, "racer").status_code == 200
    sid = anon_client.post("/api/sessions", json={"profile_id": "undergrad"}).json()["id"]
    orig = service.topic_mastery

    def slow(*a, **k):
        r = orig(*a, **k)
        time.sleep(0.2)
        return r

    monkeypatch.setattr(service, "topic_mastery", slow)
    res: list = []
    body = {"session_id": sid, "kind": "quiz_result", "topic_id": TOPIC, "payload": {"correct": 1, "total": 1}}

    def go():
        try:
            res.append(anon_client.post("/api/learner/events", json=body).status_code)
        except Exception as e:  # noqa: BLE001
            res.append(type(e).__name__)

    ts = [threading.Thread(target=go) for _ in range(2)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    assert res == [200, 200]
    with dbbase.get_session_factory()() as db:
        rows = db.query(Mastery).filter_by(topic_id=TOPIC).all()
        assert len(rows) == 1 and rows[0].attempts == 2 and rows[0].user_id is not None
        assert db.query(LearnerEvent).filter_by(session_id=sid).count() == 2
    eng.dispose()


def test_migrate_dedupes_anonymous_mastery_and_backfills_username_lower(tmp_path):
    """启动迁移：未登录掌握度重复行只留分数高的；老 users 表补 username_lower 并回填、建唯一索引；可重复跑。"""
    from sqlalchemy import create_engine, inspect, text

    from app.db import base

    eng = create_engine(f"sqlite:///{(tmp_path / 'old.db').as_posix()}")
    with eng.begin() as c:
        c.execute(text(
            "CREATE TABLE users (id VARCHAR(32) PRIMARY KEY, username VARCHAR(32) UNIQUE, password_hash VARCHAR(255), "
            "profile_id VARCHAR(64), created_at DATETIME)"
        ))
        c.execute(text("INSERT INTO users VALUES ('u1', 'Alice', 'x', NULL, '2026-09-24 00:00:00')"))
    base.Base.metadata.create_all(eng)
    with eng.begin() as c:
        for mid, uid, score in [(1, None, 0.3), (2, None, 0.8), (3, None, 0.8), (4, "u1", 0.1)]:
            c.execute(text(
                "INSERT INTO mastery (id, user_id, pack_id, profile_id, topic_id, score, attempts, updated_at) "
                "VALUES (:id, :u, 'mini-ds', 'undergrad', 'sorting', :s, 1, '2026-09-20 00:00:00')"
            ), {"id": mid, "u": uid, "s": score})
    base._migrate(eng)
    base._migrate(eng)
    with eng.begin() as c:
        rows = c.execute(text("SELECT id, user_id, score FROM mastery ORDER BY id")).all()
        assert [tuple(r) for r in rows] == [(2, None, 0.8), (4, "u1", 0.1)]
        assert c.execute(text("SELECT username_lower FROM users WHERE id='u1'")).scalar() == "alice"
    assert "ux_users_username_lower" in {ix["name"] for ix in inspect(eng).get_indexes("users")}
    eng.dispose()


def test_username_case_insensitive_via_username_lower(anon_client):
    from app.db import base as dbbase
    from app.db.models import User

    assert _register(anon_client, "Alice").status_code == 200
    anon_client.post("/api/auth/logout")
    assert _register(anon_client, "ALICE").status_code == 409
    r = _login(anon_client, "alice")
    assert r.status_code == 200 and r.json()["user"]["username"] == "Alice"
    with dbbase.get_session_factory()() as db:
        assert db.query(User).one().username_lower == "alice"


def test_login_unknown_user_still_runs_scrypt(anon_client, monkeypatch):
    """用户不存在时也跑一次密码校验（假哈希），消除"用户存不存在"的耗时差。"""
    from app.auth import service as auth_service

    seen: list[str] = []
    orig = auth_service.verify_password

    def spy(password, stored):
        seen.append(stored)
        return orig(password, stored)

    monkeypatch.setattr(auth_service, "verify_password", spy)
    assert _login(anon_client, "nobody", "whatever1").status_code == 401
    assert seen == [auth_service._DUMMY_HASH]
    assert verify_password("whatever1", auth_service._DUMMY_HASH) is False
