"""隐藏学段（catalog.yaml `hidden: true`，2026-11-29 起大学学段这样藏起来）：

- 照常加载、留在 Catalog.stages 里（教材映射、老账号不受影响），但 GET /api/catalog 不返回；
- 注册 / 演示账号 / 改学段拿它（或它的教材）当新选择 → 422；
- 已经在这个学段的老账号：照常登录、上课；PATCH /me 原样提交自己的学段不报错，换到可见学段后就回不去了。

测试用目录 tests/packs/catalog.yaml 不动（别的用例依赖其中可见的 university）；这里复制一份测试包到临时目录，
把 university 标成 hidden，再用 WICKMIND_PACKS_DIR 指过去。
"""

from __future__ import annotations

import shutil

import pytest
import yaml

from app.packs import loader
from tests import authutil
from tests.conftest import TEST_PACKS_DIR


def _hidden_packs(tmp_path, *, default_stage: str = "junior"):
    for name in ("mini-k12", "mini-ds"):
        shutil.copytree(TEST_PACKS_DIR / name, tmp_path / name)
    raw = yaml.safe_load((TEST_PACKS_DIR / "catalog.yaml").read_text(encoding="utf-8"))
    for st in raw["stages"]:
        if st["id"] == "university":
            st["hidden"] = True
    raw["default"]["stage"] = default_stage
    (tmp_path / "catalog.yaml").write_text(yaml.safe_dump(raw, allow_unicode=True), encoding="utf-8")
    return tmp_path


@pytest.fixture
def hide_university(tmp_path, monkeypatch):
    """调用后 university 变成隐藏学段（之前建的账号就是"老账号"）。"""
    base = _hidden_packs(tmp_path)
    return lambda: monkeypatch.setenv("WICKMIND_PACKS_DIR", str(base))


def test_loader_keeps_hidden_stage(tmp_path, monkeypatch):
    monkeypatch.setenv("WICKMIND_PACKS_DIR", str(_hidden_packs(tmp_path)))
    cat = loader.load_catalog(strict=True)
    assert [s.id for s in cat.stages] == ["primary", "junior", "university"]
    assert [s.id for s in cat.visible_stages()] == ["primary", "junior"]
    uni = cat.stage("university")
    assert uni.hidden and uni.textbooks == ["mini-ds-default"]
    assert not cat.stage("junior").hidden
    assert cat.stage_of_textbook("mini-ds-default").id == "university"   # 教材映射照旧


def test_default_cannot_be_hidden(tmp_path, monkeypatch):
    monkeypatch.setenv("WICKMIND_PACKS_DIR", str(_hidden_packs(tmp_path, default_stage="university")))
    cat = loader.load_catalog()
    assert cat.default.stage == "primary" and cat.default.textbook == "tb-primary"
    assert any("university" in p for p in cat.problems)


def test_catalog_api_skips_hidden(anon_client, hide_university):
    hide_university()
    data = anon_client.get("/api/catalog").json()
    assert [s["id"] for s in data["stages"]] == ["primary", "junior"]
    assert data["default"]["stage"] == "junior"


def test_register_and_demo_reject_hidden(anon_client, hide_university):
    hide_university()
    assert authutil.register(anon_client, "大学生", stage_id="university").status_code == 422
    assert authutil.register(anon_client, "大学生", textbook_id="mini-ds-default").status_code == 422
    assert anon_client.post("/api/auth/demo", json={"stage_id": "university"}).status_code == 422
    # 可见学段照常
    assert anon_client.post("/api/auth/demo", json={"stage_id": "junior"}).status_code == 200
    me = authutil.register_ok(anon_client, "初中生", stage_id="junior")
    assert me["stage_id"] == "junior"
    # 已登录账号想换到隐藏学段 / 它的教材 → 422，账号不变
    assert anon_client.patch("/api/auth/me", json={"stage_id": "university"}).status_code == 422
    assert anon_client.patch("/api/auth/me", json={"textbook_id": "mini-ds-default"}).status_code == 422
    assert anon_client.get("/api/auth/me").json()["user"]["stage_id"] == "junior"


def test_old_hidden_stage_account_still_works(anon_client, hide_university):
    # 隐藏之前建好的大学账号与大学演示账号
    old = authutil.register_ok(anon_client, "老大学生", stage_id="university")
    assert (old["pack_id"], old["profile_id"], old["textbook_id"]) == ("mini-ds", "undergrad", "mini-ds-default")
    anon_client.post("/api/auth/demo", json={"stage_id": "university"})
    anon_client.post("/api/auth/logout")
    hide_university()

    # 演示账号不能再一键进入，但用密码照样能登录
    assert anon_client.post("/api/auth/demo", json={"stage_id": "university"}).status_code == 422
    r = authutil.login(anon_client, "demo-university", "demo123456")
    assert r.status_code == 200 and r.json()["user"]["stage_id"] == "university"
    anon_client.post("/api/auth/logout")

    assert authutil.login(anon_client, "老大学生").status_code == 200
    me = anon_client.get("/api/auth/me").json()["user"]
    assert (me["stage_id"], me["pack_id"], me["profile_id"]) == ("university", "mini-ds", "undergrad")
    # 不带 pack_id 的请求按账号的课程包走：上课会话、目录、学习记录都照常
    s = anon_client.post("/api/sessions", json={"topic_id": "traversal-recursive"})
    assert s.status_code == 200, s.text
    assert (s.json()["pack_id"], s.json()["profile_id"]) == ("mini-ds", "undergrad")
    assert anon_client.get("/api/learner/map").status_code == 200
    assert anon_client.get("/api/pack").json()["id"] == "mini-ds"
    # 原样提交自己当前的隐藏学段 / 教材不报错（改姓名时前端可能连学段一起带上）
    r = anon_client.patch("/api/auth/me", json={"display_name": "老同学", "stage_id": "university"})
    assert r.status_code == 200 and r.json()["user"]["stage_id"] == "university"
    assert anon_client.patch("/api/auth/me", json={"textbook_id": "mini-ds-default"}).status_code == 200
    # 换到可见学段可以，换过去之后就回不来了
    r = anon_client.patch("/api/auth/me", json={"stage_id": "junior"})
    assert r.status_code == 200 and r.json()["user"]["pack_id"] == "mini-k12"
    assert anon_client.patch("/api/auth/me", json={"stage_id": "university"}).status_code == 422
