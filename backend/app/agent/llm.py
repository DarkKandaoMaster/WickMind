"""OpenAI Responses API 的薄封装。

统一走 Responses API（gpt-5.x 带工具时 chat.completions 会 400）。
流式输出统一转成简单事件字典，供上层组装 SSE。
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from typing import Any

from openai import AsyncOpenAI

from ..config import get_settings

_client: AsyncOpenAI | None = None


def get_client() -> AsyncOpenAI:
    global _client
    if _client is None:
        s = get_settings()
        _client = AsyncOpenAI(api_key=s.openai_api_key, base_url=s.openai_base_url)
    return _client


async def stream_text(
    *,
    model: str,
    instructions: str,
    input: list[dict[str, Any]] | str,
    reasoning_effort: str | None = None,
    max_output_tokens: int | None = None,
) -> AsyncIterator[dict[str, Any]]:
    """产出事件：{"type": "delta", "text"} / {"type": "done", "text", "usage"}。"""
    kwargs: dict[str, Any] = {"model": model, "instructions": instructions, "input": input}
    if reasoning_effort:
        kwargs["reasoning"] = {"effort": reasoning_effort}
    if max_output_tokens:
        kwargs["max_output_tokens"] = max_output_tokens

    parts: list[str] = []
    async with get_client().responses.stream(**kwargs) as stream:
        async for event in stream:
            if event.type == "response.output_text.delta":
                parts.append(event.delta)
                yield {"type": "delta", "text": event.delta}
        final = await stream.get_final_response()
    usage = None
    if final.usage:
        usage = {"input": final.usage.input_tokens, "output": final.usage.output_tokens}
    yield {"type": "done", "text": "".join(parts), "usage": usage}
