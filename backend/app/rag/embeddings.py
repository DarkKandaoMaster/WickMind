"""向量化：OpenAI embeddings 的同步（ingest）与异步（查询）封装。返回 L2 归一化后的向量。"""

from __future__ import annotations

import numpy as np
from openai import AsyncOpenAI, OpenAI

from ..config import get_settings
from ..agent.llm import CLIENT_MAX_RETRIES, CLIENT_TIMEOUT

_BATCH = 64


def _normalize(vecs: np.ndarray) -> np.ndarray:
    norms = np.linalg.norm(vecs, axis=1, keepdims=True)
    norms[norms == 0] = 1.0
    return (vecs / norms).astype(np.float32)


def embed_texts(texts: list[str], model: str | None = None) -> np.ndarray:
    s = get_settings()
    model = model or s.models.embedding
    client = OpenAI(
        api_key=s.openai_api_key, base_url=s.openai_base_url,
        timeout=CLIENT_TIMEOUT, max_retries=CLIENT_MAX_RETRIES,
    )
    out: list[list[float]] = []
    for i in range(0, len(texts), _BATCH):
        batch = [t.replace("\n", " ") for t in texts[i : i + _BATCH]]
        resp = client.embeddings.create(model=model, input=batch)
        out.extend(d.embedding for d in resp.data)
    return _normalize(np.asarray(out, dtype=np.float32))


async def embed_query(text: str, model: str | None = None) -> np.ndarray:
    s = get_settings()
    model = model or s.models.embedding
    client = AsyncOpenAI(
        api_key=s.openai_api_key, base_url=s.openai_base_url,
        timeout=CLIENT_TIMEOUT, max_retries=CLIENT_MAX_RETRIES,
    )
    resp = await client.embeddings.create(model=model, input=[text.replace("\n", " ")])
    return _normalize(np.asarray([resp.data[0].embedding], dtype=np.float32))[0]
