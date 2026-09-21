from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.db import base as dbbase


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
