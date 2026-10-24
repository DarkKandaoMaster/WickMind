"""OpenAI Responses API 的薄封装。

统一走 Responses API（gpt-5.x 带工具时 chat.completions 会 400）。
流式输出统一转成简单事件字典，供上层组装 SSE。
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from typing import Any

import httpx
from openai import AsyncOpenAI

from ..config import DATA_DIR, get_settings

_client: AsyncOpenAI | None = None

# SDK 默认 connect 超时 5 s、重试 2 次；经代理（老师机器 Clash TUN）建连偶尔超过 5 s，
# 三次都撞上就整条请求 APITimeoutError。放宽建连时间、多给一次重试。
CLIENT_TIMEOUT = httpx.Timeout(600.0, connect=20.0)
CLIENT_MAX_RETRIES = 4


def _log_usage(kind: str, model: str, resp: Any) -> None:
    """把每次调用的 token 用量追加到 data/logs/llm-usage.jsonl（核算费用用；失败不影响主流程）。"""
    try:
        u = getattr(resp, "usage", None)
        if not u:
            return
        import json
        import time

        log_dir = DATA_DIR / "logs"
        log_dir.mkdir(parents=True, exist_ok=True)
        row = {"ts": time.strftime("%Y-%m-%d %H:%M:%S"), "kind": kind, "model": model,
               "input": u.input_tokens, "output": u.output_tokens}
        with open(log_dir / "llm-usage.jsonl", "a", encoding="utf-8") as f:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")
    except Exception:  # noqa: BLE001
        pass


def get_client() -> AsyncOpenAI:
    global _client
    if _client is None:
        s = get_settings()
        _client = AsyncOpenAI(
            api_key=s.openai_api_key,
            base_url=s.openai_base_url,
            timeout=CLIENT_TIMEOUT,
            max_retries=CLIENT_MAX_RETRIES,
        )
    return _client


async def stream_text(
    *,
    model: str,
    instructions: str | None,
    input: list[dict[str, Any]] | str,
    reasoning_effort: str | None = None,
    max_output_tokens: int | None = None,
    tools: list[dict[str, Any]] | None = None,
    previous_response_id: str | None = None,
) -> AsyncIterator[dict[str, Any]]:
    """产出事件：
      {"type": "delta", "text"}
      {"type": "tool_call", "call_id", "name", "arguments"}   （流结束时按顺序发出）
      {"type": "done", "text", "usage", "response_id"}
    """
    kwargs: dict[str, Any] = {"model": model, "input": input}
    if instructions:
        kwargs["instructions"] = instructions
    if reasoning_effort:
        kwargs["reasoning"] = {"effort": reasoning_effort}
    if max_output_tokens:
        kwargs["max_output_tokens"] = max_output_tokens
    if tools:
        kwargs["tools"] = tools
    if previous_response_id:
        kwargs["previous_response_id"] = previous_response_id

    parts: list[str] = []
    async with get_client().responses.stream(**kwargs) as stream:
        async for event in stream:
            if event.type == "response.output_text.delta":
                parts.append(event.delta)
                yield {"type": "delta", "text": event.delta}
        final = await stream.get_final_response()
    _log_usage("stream_text", model, final)
    for item in final.output or []:
        if getattr(item, "type", None) == "function_call":
            yield {"type": "tool_call", "call_id": item.call_id, "name": item.name, "arguments": item.arguments}
    usage = None
    if final.usage:
        usage = {"input": final.usage.input_tokens, "output": final.usage.output_tokens}
    yield {"type": "done", "text": "".join(parts), "usage": usage, "response_id": final.id}


async def generate_text(
    *,
    model: str,
    instructions: str | None,
    input: list[dict[str, Any]] | str,
    reasoning_effort: str | None = None,
    max_output_tokens: int | None = None,
) -> str:
    """非流式：一次拿到全文（生成器写 HTML / JSON 用）。"""
    kwargs: dict[str, Any] = {"model": model, "input": input}
    if instructions:
        kwargs["instructions"] = instructions
    if reasoning_effort:
        kwargs["reasoning"] = {"effort": reasoning_effort}
    if max_output_tokens:
        kwargs["max_output_tokens"] = max_output_tokens
    resp = await get_client().responses.create(**kwargs)
    _log_usage("generate_text", model, resp)
    return resp.output_text or ""


async def stream_generate(
    *,
    model: str,
    instructions: str | None,
    input: list[dict[str, Any]] | str,
    reasoning_effort: str | None = None,
    max_output_tokens: int | None = None,
) -> AsyncIterator[str]:
    """流式版 generate_text：逐段产出文字增量（不带工具）。

    生成器写大段 HTML 时用它边收边汇报真实进度；和 stream_text 分开，免得测试 / mock 替换编排器的
    stream_text 时连生成器一起被换掉。
    """
    kwargs: dict[str, Any] = {"model": model, "input": input}
    if instructions:
        kwargs["instructions"] = instructions
    if reasoning_effort:
        kwargs["reasoning"] = {"effort": reasoning_effort}
    if max_output_tokens:
        kwargs["max_output_tokens"] = max_output_tokens
    async with get_client().responses.stream(**kwargs) as stream:
        async for event in stream:
            if event.type == "response.output_text.delta" and event.delta:
                yield event.delta
        try:
            _log_usage("stream_generate", model, await stream.get_final_response())
        except Exception:  # noqa: BLE001
            pass
