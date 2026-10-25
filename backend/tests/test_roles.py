"""角色与班级：注册带姓名（必填）、/me 字段、命令行 set-role / create-class / join-class、
老师路由 401 / 403、users 新列迁移。本文件的 client 是未登录的（下面覆盖了 conftest 的 client），注册走 authutil 现造的邀请码。"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from scripts import invite
from tests import authutil


@pytest.fixture
def client(anon_client):
    return anon_client


def _register(client, username="小明", password="secret123", display_name="测试同学"):
    return authutil.register(client, username, password, display_name)


def _me(client):
    return client.get("/api/auth/me").json()["user"]


def test_register_with_display_name_and_me_fields(client):
    r = _register(client, "zhangsan", display_name="  张三  ")
    assert r.status_code == 200, r.text
    user = r.json()["user"]
    assert user["display_name"] == "张三" and user["role"] == "student" and user["class"] is None
    assert set(user) == {"id", "username", "display_name", "role", "class", "profile_id"}
    assert _me(client) == user


def test_register_requires_display_name(client):
    assert _register(client, "lisi", display_name=None).status_code == 422
    assert _register(client, "lisi", display_name="").status_code == 422


@pytest.mark.parametrize("name", ["张", "x" * 21, "<b>王五</b>"])
def test_register_bad_display_name_422(client, name):
    assert _register(client, "wangwu", display_name=name).status_code == 422


def test_patch_me_display_name_keeps_profile(client):
    _register(client, "zhaoliu", display_name="赵六")
    assert client.patch("/api/auth/me", json={"profile_id": "undergrad"}).status_code == 200
    r = client.patch("/api/auth/me", json={"display_name": "赵小六"})
    assert r.status_code == 200
    me = r.json()["user"]
    assert me["display_name"] == "赵小六" and me["profile_id"] == "undergrad"
    assert client.patch("/api/auth/me", json={"display_name": "赵"}).status_code == 422
    assert client.patch("/api/auth/me", json={"display_name": None}).json()["user"]["display_name"] is None


def test_set_role_cli_and_teacher_routes(client, capsys):
    # 未登录：老师路由 401，作业路由 401
    assert client.get("/api/teacher/classes").status_code == 401
    assert client.get("/api/assignments").status_code == 401
    _register(client, "teacher_li", display_name="李老师")
    # 学生：403；学生作业路由 200（没有班级 → 空）
    assert client.get("/api/teacher/classes").status_code == 403
    assert client.post("/api/teacher/classes", json={"name": "一班"}).status_code == 403
    assert client.get("/api/teacher/assignments").status_code == 403
    assert client.get("/api/assignments").json() == []

    invite.main(["set-role", "Teacher_Li", "teacher"])  # 用户名不区分大小写
    assert "teacher" in capsys.readouterr().out
    assert _me(client)["role"] == "teacher"
    assert client.get("/api/teacher/classes").json() == []

    invite.main(["set-role", "teacher_li", "student"])
    assert _me(client)["role"] == "student"
    assert client.get("/api/teacher/classes").status_code == 403


def test_cli_class_commands(client, capsys):
    from app.db import base as dbbase
    from app.main import app

    _register(client, "teacher_wang", display_name="王老师")
    stu = TestClient(app)
    _register(stu, "stu01", display_name="学生一")

    with pytest.raises(SystemExit):  # 不是老师不能建班
        invite.main(["create-class", "数据结构1班", "--teacher", "teacher_wang"])
    invite.main(["set-role", "teacher_wang", "teacher"])
    capsys.readouterr()
    invite.main(["create-class", "数据结构1班", "--teacher", "teacher_wang"])
    class_id = capsys.readouterr().out.strip().splitlines()[-1]
    assert len(class_id) == 32

    invite.main(["join-class", "stu01", "数据结构1班"])  # 按班级名
    me = _me(stu)
    assert me["class"] == {"id": class_id, "name": "数据结构1班"}

    # 老师能看到这个班和学生
    classes = client.get("/api/teacher/classes").json()
    assert classes == [{"id": class_id, "name": "数据结构1班", "pack_id": "mini-ds",
                        "created_at": classes[0]["created_at"], "student_count": 1}]
    students = client.get(f"/api/teacher/classes/{class_id}/students").json()
    assert [s["username"] for s in students] == ["stu01"] and students[0]["display_name"] == "学生一"

    invite.main(["list-users", "--role", "student"])
    out = capsys.readouterr().out
    assert "stu01" in out and "数据结构1班" in out and "teacher_wang" not in out
    invite.main(["list-classes"])
    assert class_id in capsys.readouterr().out

    invite.main(["leave-class", "stu01"])
    assert _me(stu)["class"] is None
    with pytest.raises(SystemExit):
        invite.main(["join-class", "stu01", "不存在的班"])
    with pytest.raises(SystemExit):
        invite.main(["set-role", "nobody", "teacher"])
    assert dbbase.get_engine() is not None


def test_teacher_cannot_see_other_teachers_class(client):
    from app.main import app

    _register(client, "t_a")
    other = TestClient(app)
    _register(other, "t_b")
    invite.main(["set-role", "t_a", "teacher"])
    invite.main(["set-role", "t_b", "teacher"])
    cid = client.post("/api/teacher/classes", json={"name": "A 班"}).json()["id"]
    assert other.get(f"/api/teacher/classes/{cid}/students").status_code == 404
    assert other.get(f"/api/teacher/classes/{cid}/mastery").status_code == 404
    assert other.get("/api/teacher/classes").json() == []
    assert client.post("/api/teacher/classes", json={"name": "  "}).status_code == 422


def test_migrate_user_role_columns(tmp_path):
    """老 users 表（没有 role / display_name / class_id）补列，老账号是 student；可重复跑；classes / assignments 建表。"""
    from sqlalchemy import create_engine, inspect, text

    from app.db import base

    url = f"sqlite:///{(tmp_path / 'old.db').as_posix()}"
    eng = create_engine(url)
    with eng.begin() as c:
        c.execute(text(
            "CREATE TABLE users (id VARCHAR(32) PRIMARY KEY, username VARCHAR(32) UNIQUE, username_lower VARCHAR(32), "
            "password_hash VARCHAR(255), profile_id VARCHAR(64), created_at DATETIME)"
        ))
        c.execute(text("INSERT INTO users VALUES ('u1', 'Old', 'old', 'x', NULL, '2026-09-20 00:00:00')"))
    base.Base.metadata.create_all(eng)
    base._migrate(eng)
    base._migrate(eng)
    insp = inspect(eng)
    cols = {c["name"] for c in insp.get_columns("users")}
    assert {"role", "display_name", "class_id"} <= cols
    assert {"classes", "assignments"} <= set(insp.get_table_names())
    with eng.begin() as c:
        assert c.execute(text("SELECT role, display_name, class_id FROM users WHERE id='u1'")).one() == ("student", None, None)
    eng.dispose()
