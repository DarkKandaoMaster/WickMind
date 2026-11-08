"""运行配置：config/settings.toml（可提交）+ config/settings.local.toml（机器差异，不提交，深度覆盖前者）
+ config/.env（密钥，不提交）。

所有路径都从仓库根目录推算，后端不依赖当前工作目录。
"""

from __future__ import annotations

import os
import tomllib
from functools import lru_cache
from pathlib import Path

from dotenv import load_dotenv
from pydantic import BaseModel, model_validator

ROOT = Path(__file__).resolve().parents[2]
CONFIG_DIR = ROOT / "config"
PACKS_DIR = ROOT / "packs"
DATA_DIR = ROOT / "data"
ENV_FILE = ROOT / "config" / ".env"
TEMPLATES_DIR = Path(__file__).resolve().parent / "agent" / "templates"


class ModelsConfig(BaseModel):
    chat: str = "gpt-6-luna"
    generator: str = "gpt-6-sol"
    embedding: str = "text-embedding-3-small"
    tts: str = "gpt-4o-mini-tts"
    image: str = "gpt-image-1-mini"     # 绘本插图
    image_quality: str = "low"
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
    """各生成器的预计耗时（秒），随 status 事件发给前端做等待态进度。

    键 = 模态名（animation / game / codelab / material），或去掉 create_ 前缀的生成器名（algo_demo），后者优先。
    """

    animation: int = 40
    algo_demo: int = 1
    material: int = 20
    game: int = 15
    codelab: int = 12
    storybook: int = 25

    def for_modality(self, modality: str) -> int | None:
        return getattr(self, modality, None)

    def for_generator(self, name: str, modality: str) -> int | None:
        """生成器名（create_algo_demo → algo_demo）有单独配置就用它，否则按模态。"""
        own = getattr(self, name.removeprefix("create_"), None)
        return own if isinstance(own, int) else self.for_modality(modality)


class SpeechConfig(BaseModel):
    """语音输入（本地 funasr）与朗读（OpenAI TTS）。"""

    asr_model: str = "iic/SenseVoiceSmall"
    asr_device: str = "auto"          # auto / cuda:0 / cpu
    asr_language: str = "auto"        # auto / zh / en
    asr_preload: bool = False         # 服务启动时后台加载模型（首次要下载约 900 MB）；数据结构版不开语音
    tts_engine: str = "openai"        # openai：服务端合成（质量好但本机网络首字节 6～19 s）；browser：浏览器 speechSynthesis（即时）
    tts_voice: str = "nova"
    tts_instructions: str = "用亲切、清晰、稍慢的普通话朗读给学生听，语气温和自然，不要念出符号。"
    tts_max_chars: int = 1500
    tts_chunk_chars: int = 80         # 按句切段并行合成，首段更短，声音更早出来
    tts_fallback_seconds: int = 10    # 服务端这么久还没出声，前端改用浏览器 speechSynthesis


class CoderunConfig(BaseModel):
    """C / C++ / Python 运行器（backend/app/coderun/）。机器差异（gcc_dir / python_exe）写在 config/settings.local.toml。"""

    gcc_dir: str = ""                 # 空 = 用 PATH 上的 gcc / g++
    python_exe: str = ""              # 学生 Python 程序用的解释器；空 = 后端自己的解释器（sys.executable）
    python_time_factor: float = 3.0   # Python 的墙钟 / CPU 上限 = 配置值（或题目 time_limit_ms）× 该系数
    compile_timeout_s: float = 15
    run_timeout_s: float = 3          # 墙钟
    cpu_time_s: float = 2             # 用户态 CPU 时间（Job 限制，Windows 上检查粒度较粗，墙钟才是主要限制）
    memory_mb: int = 256
    output_kb: int = 64               # stdout / stderr 各自的上限
    max_concurrency: int = 2
    queue_timeout_s: float = 20       # 排队超过这么久返回 busy
    link: str = "static"              # static：-static；path：子进程 PATH 注入 gcc_dir（exe 依赖 libstdc++ DLL）
    keep_workdirs: bool = False       # true = 保留 data/coderun/<uuid>/ 方便排查


class Settings(BaseModel):
    # 默认课程包（没有任何上下文时兜底）；旧配置里的 active_pack 当作它的别名
    default_pack: str = "k12-ai"
    models: ModelsConfig = ModelsConfig()
    chat: ChatConfig = ChatConfig()
    rag: RagConfig = RagConfig()
    server: ServerConfig = ServerConfig()
    expected_seconds: ExpectedSecondsConfig = ExpectedSecondsConfig()
    speech: SpeechConfig = SpeechConfig()
    coderun: CoderunConfig = CoderunConfig()

    # 来自 .env
    database_url: str = ""
    openai_api_key: str = ""
    openai_base_url: str | None = None

    @model_validator(mode="before")
    @classmethod
    def _legacy_active_pack(cls, data):
        if isinstance(data, dict) and "active_pack" in data and "default_pack" not in data:
            data = {**data, "default_pack": data["active_pack"]}
        return data

    @property
    def active_pack(self) -> str:
        """旧名字，= default_pack。"""
        return self.default_pack

    @property
    def pack_dir(self) -> Path:
        return PACKS_DIR / self.default_pack


def _deep_merge(base: dict, override: dict) -> dict:
    """override 覆盖 base；两边都是表（dict）时逐键递归合并。"""
    out = dict(base)
    for k, v in override.items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _deep_merge(out[k], v)
        else:
            out[k] = v
    return out


def load_raw_settings(config_dir: Path = CONFIG_DIR) -> dict:
    """读 settings.toml，再用 settings.local.toml（gitignore，机器差异：gcc_dir、asr_device 等）深度覆盖。"""
    raw: dict = {}
    for name in ("settings.toml", "settings.local.toml"):
        path = config_dir / name
        if path.exists():
            raw = _deep_merge(raw, tomllib.loads(path.read_text(encoding="utf-8")))
    return raw


@lru_cache
def get_settings() -> Settings:
    load_dotenv(ENV_FILE, override=False)
    settings = Settings(**load_raw_settings())
    settings.database_url = os.environ.get("DATABASE_URL", "")
    settings.openai_api_key = os.environ.get("OPENAI_API_KEY", "")
    settings.openai_base_url = os.environ.get("OPENAI_BASE_URL") or None
    DATA_DIR.mkdir(exist_ok=True)
    return settings
