from __future__ import annotations

import os
from pathlib import Path

# 所有测试都用测试专用小课程包 backend/tests/packs/mini-ds（稳定，不随真实课程包内容变）。
# 必须在 import app 之前设好：packs.loader 按这两个环境变量找课程包目录与活动课程包。
# 要测真实课程包时用 load_pack("data-structures", base_dir=app.config.PACKS_DIR)。
TEST_PACKS_DIR = Path(__file__).resolve().parent / "packs"
TEST_PACK_ID = "mini-ds"
TEST_PROFILE_ID = "undergrad"
os.environ["WICKMIND_PACKS_DIR"] = str(TEST_PACKS_DIR)
os.environ["WICKMIND_ACTIVE_PACK"] = TEST_PACK_ID

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.config import get_settings  # noqa: E402
from app.db import base as dbbase  # noqa: E402

# 直接读 settings.active_pack 的代码（scripts/ingest 等）也指到小课程包
get_settings().active_pack = TEST_PACK_ID


@pytest.fixture(autouse=True)
def _no_network_embeddings(monkeypatch):
    """测试不联网：查询向量化直接失败，编排器按"检索失败"处理（需要检索结果的用例自己替换 retriever.retrieve）。"""

    async def _offline(*_a, **_k):
        raise RuntimeError("测试环境不调用 embedding 接口")

    monkeypatch.setattr("app.rag.retriever.embed_query", _offline)


@pytest.fixture(autouse=True)
def _no_trace_verify_hook(monkeypatch):
    """代码追踪题的 C 运行器校验钩子（codelab 在 import 时装到 quiz.verify_hook）默认关掉：
    题库 / 练习生成器的用例按"未接入"写；要测真钩子的用例自己 monkeypatch 装上 codelab._trace_hook。"""
    from app.agent.generators import quiz

    monkeypatch.setattr(quiz, "verify_hook", None)


@pytest.fixture
def app_db(monkeypatch):
    """内存 SQLite + 不建库 / 不加载 ASR 的 app（各 client fixture 共用同一个库）。"""
    dbbase.reset_for_tests("sqlite://")
    monkeypatch.setattr("app.main.init_db", lambda: None)
    # 测试里不加载本地 ASR 模型
    monkeypatch.setattr("app.speech.asr.preload", lambda: None)

    from app.main import app

    return app


@pytest.fixture
def anon_client(app_db):
    """未登录的测试客户端（测注册 / 登录 / 401 用）。"""
    with TestClient(app_db) as c:
        yield c


@pytest.fixture
def client(app_db):
    """已登录的测试客户端（阶段三强制登录）：库里先有老师 test_teacher 与他的班级"测试班"，
    本客户端用该班学生码注册的学生 test_student（姓名"测试学生"）。
    附加属性：c.user（注册回包的用户对象）、c.user_id、c.class_id、c.teacher_id。"""
    from tests import authutil

    teacher_id, class_id = authutil.bootstrap_class()
    with TestClient(app_db) as c:
        code = authutil.make_invite("student", class_id)
        c.user = authutil.register_ok(c, "test_student", "测试学生", invite_code=code)
        c.user_id = c.user["id"]
        c.class_id = class_id
        c.teacher_id = teacher_id
        yield c


@pytest.fixture
def teacher_client(app_db, client):
    """已登录的老师客户端：client 所在班级"测试班"的老师 test_teacher。附加属性同 client。"""
    from tests import authutil

    with TestClient(app_db) as c:
        r = authutil.login(c, "test_teacher")
        assert r.status_code == 200, r.text
        c.user = r.json()["user"]
        c.user_id = c.user["id"]
        c.class_id = client.class_id
        c.teacher_id = client.teacher_id
        yield c


@pytest.fixture
def fake_llm(monkeypatch):
    """把 llm.stream_text 换成固定回复，并记录收到的 instructions / input。"""
    calls: list[dict] = []

    async def _fake(**kwargs):
        calls.append(kwargs)
        for piece in ["你好", "，我是", "小灯。"]:
            yield {"type": "delta", "text": piece}
        yield {"type": "done", "text": "你好，我是小灯。", "usage": {"input": 1, "output": 1}}

    monkeypatch.setattr("app.agent.orchestrator.llm.stream_text", _fake)
    return calls
