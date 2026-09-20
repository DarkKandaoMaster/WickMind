"""运行配置：config/settings.toml（可提交）+ config/.env（密钥，不提交）。

所有路径都从仓库根目录推算，后端不依赖当前工作目录。
"""

from __future__ import annotations

import os
import tomllib
from functools import lru_cache
from pathlib import Path

from dotenv import load_dotenv
from pydantic import BaseModel

ROOT = Path(__file__).resolve().parents[2]
CONFIG_DIR = ROOT / "config"
PACKS_DIR = ROOT / "packs"
DATA_DIR = ROOT / "data"
ENV_FILE = ROOT / "config" / ".env"
TEMPLATES_DIR = Path(__file__).resolve().parent / "agent" / "templates"


class ModelsConfig(BaseModel):
    chat: str = "gpt-5.4-mini"
    generator: str = "gpt-5.4"
    embedding: str = "text-embedding-3-small"
    image: str = "gpt-image-1-mini"
    image_quality: str = "low"
    tts: str = "gpt-4o-mini-tts"
    reasoning_effort: str = "low"
    generator_reasoning_effort: str = "medium"


class ChatConfig(BaseModel):
    history_turns: int = 12


class RagConfig(BaseModel):
    top_k: int = 4
    min_score: float = 0.35


class ServerConfig(BaseModel):
    host: str = "127.0.0.1"
    port: int = 8000


class ExpectedSecondsConfig(BaseModel):
    """各模态生成器的预计耗时（秒），随 status 事件发给前端做等待态进度；键 = profile.modalities 里的模态名。"""

    animation: int = 40
    storybook: int = 25
    material: int = 20
    game: int = 15
    codelab: int = 12

    def for_modality(self, modality: str) -> int | None:
        return getattr(self, modality, None)


class Settings(BaseModel):
    active_pack: str = "k12-ai"
    models: ModelsConfig = ModelsConfig()
    chat: ChatConfig = ChatConfig()
    rag: RagConfig = RagConfig()
    server: ServerConfig = ServerConfig()
    expected_seconds: ExpectedSecondsConfig = ExpectedSecondsConfig()

    # 来自 .env
    database_url: str = ""
    openai_api_key: str = ""
    openai_base_url: str | None = None

    @property
    def pack_dir(self) -> Path:
        return PACKS_DIR / self.active_pack


@lru_cache
def get_settings() -> Settings:
    load_dotenv(ENV_FILE, override=False)
    toml_path = CONFIG_DIR / "settings.toml"
    raw = tomllib.loads(toml_path.read_text(encoding="utf-8")) if toml_path.exists() else {}
    settings = Settings(**raw)
    settings.database_url = os.environ.get("DATABASE_URL", "")
    settings.openai_api_key = os.environ.get("OPENAI_API_KEY", "")
    settings.openai_base_url = os.environ.get("OPENAI_BASE_URL") or None
    DATA_DIR.mkdir(exist_ok=True)
    return settings
