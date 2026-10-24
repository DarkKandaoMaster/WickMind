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

# 直接读 settings.active_pack 的代码（scripts/ingest、tools/seed_demo）也指到小课程包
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
def client(monkeypatch):
    """内存 SQLite + 假 LLM 的测试客户端。"""
    dbbase.reset_for_tests("sqlite://")
    monkeypatch.setattr("app.main.init_db", lambda: None)
    # 测试里不加载本地 ASR 模型
    monkeypatch.setattr("app.speech.asr.preload", lambda: None)

    from app.main import app

    with TestClient(app) as c:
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
