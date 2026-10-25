"""邀请码注册与强制登录（阶段三 P3-1 / P3-2，契约 contract-p3-auth §1～§3）。

- 注册：无码 / 错码 / 用完 / 过期 / 禁用 → 403 "邀请码不对或已失效"；老师码得 teacher；学生码进对应班级；used_count + 1。
- 并发抢最后一个名额：只有一个人注册成功。
- 老师邀请码接口：建 / 列 / 禁用；别的老师的班 / 码 404；学生 403；未登录 401。
- 强制登录：未登录访问业务接口 401（含 SSE /api/chat）；例外路由匿名可访问。
- 命令行 scripts.invite create / list-invites / disable-invite；_migrate 给老库建 invite_codes 表。
"""

from __future__ import annotations

import threading
import time
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from app.auth import invites
from app.db import base as dbbase
from app.db.models import InviteCode, User
from scripts import invite as cli
from tests import authutil

BAD = {"detail": "邀请码不对或已失效"}


def _now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _reg(c, username, code, display_name="测试同学"):
    return c.post("/api/auth/register", json={
        "username": username, "password": "secret123", "display_name": display_name, "invite_code": code,
    })


def _used(code: str) -> int:
    with authutil.db() as db:
        return db.get(InviteCode, code).used_count


# ---------------------------------------------------------------- 注册
def test_register_rejects_bad_codes(anon_client):
    c = anon_client
    _, class_id = authutil.bootstrap_class()
    cases = {
        "": None,
        "NOPE2345": None,
        "used-up": authutil.make_invite("student", class_id, max_uses=2, used_count=2),
        "expired": authutil.make_invite("student", class_id, expires_at=_now() - timedelta(minutes=1)),
        "disabled": authutil.make_invite("student", class_id, disabled=True),
    }
    for i, (label, code) in enumerate(cases.items()):
        r = _reg(c, f"user_{i}", code if code is not None else label)
        assert r.status_code == 403, label
        assert r.json() == BAD, label
    # 缺 invite_code 字段：422（请求体校验）
    r = c.post("/api/auth/register", json={"username": "user_x", "password": "secret123", "display_name": "张三"})
    assert r.status_code == 422
    # 都没建出账号，计数也没动
    with authutil.db() as db:
        assert db.query(User).filter(User.username.like("user_%")).count() == 0
    assert _used(cases["used-up"]) == 2
    # 码无效时不暴露用户名是否存在：先验码（403）再查重名
    assert _reg(c, "test_teacher", "NOPE2345").status_code == 403


def test_teacher_code_gives_teacher_and_single_use(anon_client):
    c = anon_client
    code = authutil.make_invite("teacher")
    r = _reg(c, "lao_shi", code.lower() + "  ", "李老师")  # 大小写不敏感、去空格
    assert r.status_code == 200, r.text
    u = r.json()["user"]
    assert u["role"] == "teacher" and u["class"] is None and u["display_name"] == "李老师"
    assert c.get("/api/auth/me").json()["user"] == u
    assert _used(code) == 1
    # 老师码默认只能用一次
    with TestClient(c.app) as other:
        assert _reg(other, "lao_shi2", code).json() == BAD


def test_student_code_joins_class_and_counts(teacher_client, anon_client):
    t = teacher_client
    r = t.post(f"/api/teacher/classes/{t.class_id}/invites", json={})
    assert r.status_code == 200, r.text
    inv = r.json()
    assert set(inv) == {"code", "role", "class_id", "max_uses", "used_count", "expires_at", "disabled", "note",
                        "created_at", "remaining"}
    assert inv["role"] == "student" and inv["class_id"] == t.class_id and inv["max_uses"] == 300
    assert inv["used_count"] == 0 and inv["remaining"] == 300 and inv["expires_at"] is None and inv["disabled"] is False
    code = inv["code"]
    assert len(code) == 8 and not set(code) & set("0O1I") and code.isupper()

    u = _reg(anon_client, "xue_sheng", code, "王同学").json()["user"]
    assert u["role"] == "student" and u["class"] == {"id": t.class_id, "name": "测试班"}
    assert anon_client.get("/api/assignments").status_code == 200
    names = [s["username"] for s in t.get(f"/api/teacher/classes/{t.class_id}/students").json()]
    assert "xue_sheng" in names
    listed = t.get(f"/api/teacher/classes/{t.class_id}/invites").json()
    mine = next(i for i in listed if i["code"] == code)
    assert mine["used_count"] == 1 and mine["remaining"] == 299


def test_concurrent_last_seat(monkeypatch, tmp_path, anon_client):
    """max_uses = 1 的码两个人同时注册：两人都过了"查码"，消费时只有一个 UPDATE 命中，另一个 403、不建账号。"""
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker

    from app.db.models import Base

    eng = create_engine(f"sqlite:///{(tmp_path / 'race.db').as_posix()}",
                        connect_args={"check_same_thread": False, "timeout": 10})
    Base.metadata.create_all(eng)
    monkeypatch.setattr(dbbase, "_engine", eng)
    monkeypatch.setattr(dbbase, "_SessionLocal", sessionmaker(bind=eng, expire_on_commit=False))

    _, class_id = authutil.bootstrap_class()
    code = authutil.make_invite("student", class_id, max_uses=1)
    orig = invites.peek_usable

    def slow(*a, **k):
        r = orig(*a, **k)
        time.sleep(0.3)  # 让两个请求都先通过查码
        return r

    monkeypatch.setattr(invites, "peek_usable", slow)
    res: dict[str, int] = {}

    def go(name):
        with TestClient(anon_client.app) as c:
            res[name] = _reg(c, name, code).status_code

    ts = [threading.Thread(target=go, args=(n,)) for n in ("racer_a", "racer_b")]
    [t.start() for t in ts]
    [t.join() for t in ts]
    assert sorted(res.values()) == [200, 403], res
    assert _used(code) == 1
    with authutil.db() as db:
        assert db.query(User).filter(User.username.like("racer_%")).count() == 1
    eng.dispose()


# ---------------------------------------------------------------- 老师邀请码接口
def test_teacher_invite_api_permissions(teacher_client, client, anon_client):
    t = teacher_client
    cid = t.class_id
    a = t.post(f"/api/teacher/classes/{cid}/invites", json={"max_uses": 2, "expires_in_days": 7, "note": "期中补招"}).json()
    assert a["max_uses"] == 2 and a["note"] == "期中补招" and a["expires_at"].endswith("Z")
    exp = datetime.fromisoformat(a["expires_at"].rstrip("Z"))
    assert timedelta(days=6, hours=23) < exp - _now() <= timedelta(days=7)
    b = t.post(f"/api/teacher/classes/{cid}/invites", json={}).json()
    with authutil.db() as db:  # created_at 拉开，验证倒序
        db.get(InviteCode, a["code"]).created_at = _now() - timedelta(hours=1)
        db.commit()
    listed = [i["code"] for i in t.get(f"/api/teacher/classes/{cid}/invites").json()]
    assert listed.index(b["code"]) < listed.index(a["code"])

    # 参数校验
    assert t.post(f"/api/teacher/classes/{cid}/invites", json={"max_uses": 0}).status_code == 422
    assert t.post(f"/api/teacher/classes/{cid}/invites", json={"expires_in_days": 0}).status_code == 422
    assert t.post("/api/teacher/classes/nope/invites", json={}).status_code == 404

    # 禁用后不能再注册
    r = t.post(f"/api/teacher/invites/{a['code'].lower()}/disable")
    assert r.status_code == 200 and r.json()["disabled"] is True
    assert _reg(anon_client, "late_comer", a["code"]).json() == BAD
    assert t.post("/api/teacher/invites/NOPE2345/disable").status_code == 404

    # 学生 403、未登录 401
    assert client.post(f"/api/teacher/classes/{cid}/invites", json={}).status_code == 403
    assert client.get(f"/api/teacher/classes/{cid}/invites").status_code == 403
    assert client.post(f"/api/teacher/invites/{b['code']}/disable").status_code == 403
    assert anon_client.get(f"/api/teacher/classes/{cid}/invites").status_code == 401

    # 别的老师：我的班 / 我的码一律 404；他自己的班可以建码
    with TestClient(t.app) as other:
        authutil.register_ok(other, "teacher_wang", "王老师", invite_code=authutil.make_invite("teacher"))
        assert other.post(f"/api/teacher/classes/{cid}/invites", json={}).status_code == 404
        assert other.get(f"/api/teacher/classes/{cid}/invites").status_code == 404
        assert other.post(f"/api/teacher/invites/{b['code']}/disable").status_code == 404
        cid2 = other.post("/api/teacher/classes", json={"name": "2班"}).json()["id"]
        assert other.post(f"/api/teacher/classes/{cid2}/invites", json={}).status_code == 200
        # 老师码（不属于任何班）也不能经老师接口禁用
        tcode = authutil.make_invite("teacher")
        assert other.post(f"/api/teacher/invites/{tcode}/disable").status_code == 404


# ---------------------------------------------------------------- 强制登录
PROTECTED = [
    ("get", "/api/sessions", None),
    ("post", "/api/sessions", {}),
    ("get", "/api/sessions/whatever", None),
    ("post", "/api/chat", {"session_id": "x", "text": "hi"}),
    ("post", "/api/learner/events", {"session_id": "x", "kind": "code_run"}),
    ("get", "/api/learner/map", None),
    ("get", "/api/learner/overview", None),
    ("get", "/api/learner/report", None),
    ("get", "/api/learner/mastery", None),
    ("delete", "/api/learner/mastery", None),
    ("post", "/api/code/run", {"code": "int main(){}", "lang": "c"}),
    ("post", "/api/code/submit", {"session_id": "x", "artifact_id": "y", "code": ""}),
    ("get", "/api/assignments", None),
    ("get", "/api/teacher/classes", None),
    ("get", "/api/speech/status", None),
    ("get", "/api/auth/me", None),
    ("patch", "/api/auth/me", {"display_name": "张三"}),
]


@pytest.mark.parametrize("method,path,body", PROTECTED)
def test_protected_routes_401(anon_client, method, path, body):
    kw = {"json": body} if body is not None else {}
    r = getattr(anon_client, method)(path, **kw)
    assert r.status_code == 401, (path, r.status_code, r.text[:200])
    assert r.json() == {"detail": "请先登录"}
    assert "text/event-stream" not in r.headers.get("content-type", "")


def test_invalid_token_is_401(anon_client):
    anon_client.cookies.set("wm_session", "not-a-real-token")
    assert anon_client.get("/api/sessions").status_code == 401


def test_public_routes_anonymous(anon_client):
    c = anon_client
    assert c.get("/api/health").json() == {"ok": True}
    pack = c.get("/api/pack")
    assert pack.status_code == 200 and pack.json()["id"] == "mini-ds"
    assert c.get("/api/pack/syllabus/undergrad").status_code == 200
    assert c.get("/api/code/info").status_code == 200
    # /api/media 是静态文件挂载：不存在的文件 404（不是 401）
    assert c.get("/api/media/no-such-dir/no-such-file.txt").status_code == 404
    # 登录 / 注册 / 登出本身不要求登录
    assert c.post("/api/auth/login", json={"username": "nobody", "password": "whatever1"}).status_code == 401
    assert c.post("/api/auth/logout").status_code == 200
    assert _reg(c, "someone", "NOPE2345").status_code == 403


def test_logged_in_client_works(client, teacher_client):
    assert client.get("/api/sessions").status_code == 200
    assert client.get("/api/auth/me").json()["user"]["class"] == {"id": client.class_id, "name": "测试班"}
    assert teacher_client.get("/api/teacher/classes").status_code == 200
    assert teacher_client.get("/api/auth/me").json()["user"]["role"] == "teacher"


# ---------------------------------------------------------------- 命令行
def test_cli_invites(client, capsys):
    cli.main(["create", "--role", "teacher", "--note", "老师"])
    tcode = capsys.readouterr().out.strip().splitlines()[-1]
    with authutil.db() as db:
        inv = db.get(InviteCode, tcode)
        assert inv.role == "teacher" and inv.max_uses == 1 and inv.class_id is None and inv.note == "老师"

    with pytest.raises(SystemExit):  # 学生码必须带班级
        cli.main(["create", "--role", "student"])
    with pytest.raises(SystemExit):  # 班级不存在
        cli.main(["create", "--role", "student", "--class", "没有这个班"])
    with pytest.raises(SystemExit):  # 老师码不绑班级
        cli.main(["create", "--role", "teacher", "--class", "测试班"])
    capsys.readouterr()
    cli.main(["create", "--role", "student", "--class", "测试班", "--expires-days", "30"])
    scode = capsys.readouterr().out.strip().splitlines()[-1]
    with authutil.db() as db:
        inv = db.get(InviteCode, scode)
        assert inv.role == "student" and inv.max_uses == 300 and inv.class_id == client.class_id and inv.expires_at

    cli.main(["list-invites"])
    out = capsys.readouterr().out
    assert tcode in out and scode in out and "测试班" in out
    cli.main(["disable-invite", scode.lower()])
    assert "已禁用" in capsys.readouterr().out
    cli.main(["list-invites", "--class", "测试班"])
    assert scode not in capsys.readouterr().out
    cli.main(["list-invites", "--all"])
    out = capsys.readouterr().out
    assert scode in out and "已禁用" in out
    with pytest.raises(SystemExit):
        cli.main(["disable-invite", "NOPE2345"])

    # 命令行出的老师码能注册成老师
    with TestClient(client.app) as c:
        u = authutil.register_ok(c, "cli_teacher", "周老师", invite_code=tcode)
        assert u["role"] == "teacher"


# ---------------------------------------------------------------- 迁移
def test_migrate_creates_invite_codes(tmp_path):
    """老库（没有 invite_codes）只跑 _migrate 也会建表；可重复跑；老账号仍是 student。"""
    from sqlalchemy import create_engine, inspect, text

    eng = create_engine(f"sqlite:///{(tmp_path / 'old.db').as_posix()}")
    with eng.begin() as c:
        c.execute(text(
            "CREATE TABLE users (id VARCHAR(32) PRIMARY KEY, username VARCHAR(32) UNIQUE, username_lower VARCHAR(32), "
            "password_hash VARCHAR(255), profile_id VARCHAR(64), created_at DATETIME)"
        ))
        c.execute(text("INSERT INTO users VALUES ('u1', 'Old', 'old', 'x', NULL, '2026-09-20 00:00:00')"))
    dbbase._migrate(eng)
    dbbase._migrate(eng)
    assert "invite_codes" in set(inspect(eng).get_table_names())
    with eng.begin() as c:
        assert c.execute(text("SELECT role FROM users WHERE id='u1'")).scalar() == "student"
        c.execute(text("INSERT INTO invite_codes (code, role, max_uses, note, created_at) "
                       "VALUES ('ABCDEFGH', 'teacher', 1, '', '2026-10-25 00:00:00')"))
        row = c.execute(text("SELECT used_count, disabled FROM invite_codes")).one()
        assert tuple(row) == (0, 0)  # server_default
    eng.dispose()
