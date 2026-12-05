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
from pydantic import BaseModel, Field, model_validator

ROOT = Path(__file__).resolve().parents[2]
CONFIG_DIR = ROOT / "config"
PACKS_DIR = ROOT / "packs"
DATA_DIR = ROOT / "data"
ENV_FILE = ROOT / "config" / ".env"
TEMPLATES_DIR = Path(__file__).resolve().parent / "agent" / "templates"


class ModelsConfig(BaseModel):
    chat: str = "gpt-6-luna"
    generator: str = "gpt-6.2-astra"
    embedding: str = "text-embedding-3-small"
    tts: str = "gpt-4o-mini-tts"
    image: str = "gpt-image-2.6-sunburst"  # 绘本插图
    image_quality: str = "low"
    reasoning_effort: str = "low"
    generator_reasoning_effort: str = "medium"
    material: str = ""                    # 讲义 / 课件 / 习题生成器（create_material）；空 = 用 generator
    material_reasoning_effort: str = ""   # 空 = 用 generator_reasoning_effort


class ChatConfig(BaseModel):
    history_turns: int = 12


class RagConfig(BaseModel):
    top_k: int = 4
    min_score: float = 0.35
    cite_min_score: float = 0.60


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
    asr_preload: bool = False         # 服务启动时后台加载模型（首次要下载约 900 MB）；K12 四个学段开语音，大学不开
    tts_engine: str = "openai"        # openai：服务端合成（质量好但本机网络首字节 6～19 s）；browser：浏览器 speechSynthesis（即时）
    tts_voice: str = "marin"          # 11-28 起与实时通话 / 预合成配音同一个声音
    tts_instructions: str = "用亲切、清晰、稍慢的普通话朗读给学生听，语气温和自然，不要念出符号。"
    # 按学段画风（profile.scene_style：kid / teen）的语气；profile.voice_style 优先，都没有用 tts_instructions（speech/tts.instructions_for）
    tts_style_instructions: dict[str, str] = Field(default_factory=lambda: {
        "kid": "你是小学生的好朋友“小灯”。用温暖、活泼、带笑意的普通话说话，语速稍慢、吐字清楚，像在和小朋友面对面聊天；不要念出符号。",
        "teen": "你是中学生的学习伙伴“小灯”。用自然、清晰、友好的普通话说话，语速适中，像亲切的学长学姐在讲解，不要幼儿腔；不要念出符号。",
    })
    tts_max_chars: int = 1500
    tts_chunk_chars: int = 80         # 按句切段并行合成，首段更短，声音更早出来
    tts_fallback_seconds: int = 10    # 服务端这么久还没出声，前端改用浏览器 speechSynthesis


class RealtimeConfig(BaseModel):
    """和小灯实时语音通话（OpenAI Realtime API，经后端 WebSocket 中转；backend/app/realtime/）。

    协议依据（2026-11-28 查的官方文档）：
    - https://developers.openai.com/api/docs/guides/realtime-websocket   wss://api.openai.com/v1/realtime?model=…，Authorization: Bearer
    - https://developers.openai.com/api/docs/guides/realtime-conversations   session.update / 打断 / 函数调用流程
    - https://developers.openai.com/api/reference/resources/realtime/client-events   session 字段、取值范围
    - https://developers.openai.com/api/reference/resources/realtime/server-events   服务端事件名
    - https://developers.openai.com/api/docs/guides/realtime-vad   server_vad / semantic_vad
    - https://developers.openai.com/api/docs/models/gpt-realtime-2.1-mini
    """

    enabled: bool = True
    # gpt-realtime-2.1-mini：文档称"distilled reasoning model for faster, lower-cost realtime voice interactions"，
    # 支持函数调用（检索教材要用）；音频单价是 gpt-realtime-2.1 的约 1/3（$10 / $20 每百万 token 对 $32 / $64）。
    # gpt-live-1.1 走另一套 /v1/live/sessions 接口、工具只能"委派"给 Responses，接不上我们自己的检索工具，不选。
    model: str = "gpt-realtime-2.1-mini"
    url: str = ""                     # 空 = 由 OPENAI_BASE_URL（没有则 https://api.openai.com/v1）推出 wss://…/realtime
    # 出网代理：空 = 读环境变量 HTTPS_PROXY / https_proxy / ALL_PROXY（遵守 NO_PROXY）；"none" = 直连；
    # 也可直接写 "http://127.0.0.1:7890"。websockets 库按 HTTP CONNECT 走代理（socks5:// 要另装 python-socks）。
    proxy: str = ""
    connect_timeout_s: float = 20     # 连上游（含代理握手）超时；经 Clash 偶尔要十几秒
    voice: str = "marin"              # 文档推荐 marin / cedar；第一次出声后不能再换
    speed: float = 1.0                # 0.25～1.5
    reasoning_effort: str = "low"     # minimal / low（文档默认）/ medium / high / xhigh；空 = 不传
    max_output_tokens: int = 4096     # 1～4096；音频 token 也算（约 20 个 / 秒），1024 实测会截断 25 s 的回答
    # 输入转写（学生说的话落库、显示字幕）。gpt-4o-transcribe 收 language（ISO-639-1）；
    # gpt-transcribe / gpt-live-transcribe 收 languages 数组（代码按模型名自动选字段）
    transcription_model: str = "gpt-4o-transcribe"
    transcription_language: str = "zh"
    transcription_prompt: str = ""    # 只有 gpt-4o-transcribe / whisper-1 用；空 = 不传
    noise_reduction: str = "near_field"   # near_field（手机 / 耳麦）/ far_field（笔记本 / 会场外放）/ 空 = 关
    # 断句：semantic_vad 按"话有没有说完"判断，孩子说话停顿多，比按静音时长切更不容易抢话；
    # eagerness low / medium（= auto）/ high，最长等待 8 / 4 / 2 s。改 server_vad 时用下面三个参数
    turn_detection: str = "semantic_vad"
    vad_eagerness: str = "auto"
    vad_threshold: float = 0.5
    vad_prefix_padding_ms: int = 300
    vad_silence_duration_ms: int = 500
    greet: bool = True                # 接通后小灯先开口打招呼
    history_turns: int = 6            # 带进通话的最近文字对话轮数（挂断前后能接着聊）
    max_call_seconds: int = 600       # 单次通话上限（文档：单个 Realtime 会话最长 60 分钟）
    idle_timeout_seconds: int = 90    # 这么久双方都没说话就挂断
    max_concurrent: int = 20          # 全站同时通话数上限（防费用失控）
    answer_chars_ratio: float = 0.3   # 通话里每次开口的字数上限 = profile.max_answer_chars × 该系数

    # ---- 上游选择（12-06）：realtime = 上面这套 OpenAI Realtime（/v1/realtime）；live = GPT-Live（/v1/live/sessions，
    # backend/app/realtime/live.py）。环境变量 WICKMIND_REALTIME_API 非空时覆盖本项（另起端口测试用）。
    # GPT-Live 依据（2026-12-06 官方文档）：guides/live、voice-websockets?api=live、live-conversations、live-delegation、
    # live-migration、live-prompting、reference/resources/live/primary-websocket、models/gpt-live-1.1。
    # Live 下只用到上面的 enabled / proxy / connect_timeout_s / voice（live_voice 空时）/ greet / history_turns /
    # max_call_seconds / idle_timeout_seconds / max_concurrent / answer_chars_ratio；转写、VAD、降噪、speed、
    # reasoning_effort、max_output_tokens 在 Live 里没有对应设置（由模型自己管）。
    api: str = "realtime"
    live_model: str = "gpt-live-1.1"
    live_url: str = ""                # 空 = 由 OPENAI_BASE_URL 推出 wss://…/v1/live/sessions
    live_voice: str = ""              # 空 = 用 voice；开场后不能换
    # 委托后端（Responses delegation）：Live 模型决定"要查课本 / 要放演示"时交给它，它调 search_course / show_demo
    live_delegate_model: str = ""     # 空 = 用 [models] chat
    live_delegate_reasoning: str = "low"   # none / minimal / low / medium / high / xhigh（以模型支持为准）；空 = 不传
    live_delegate_service_tier: str = ""   # 空 = 不传；可填 auto / default / flex / priority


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
    expected_seconds: ExpectedSecondsConfig = ExpectedSecondsConfig()
    speech: SpeechConfig = SpeechConfig()
    realtime: RealtimeConfig = RealtimeConfig()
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
    rt_api = (os.environ.get("WICKMIND_REALTIME_API") or "").strip()
    if rt_api:
        settings.realtime.api = rt_api
    DATA_DIR.mkdir(exist_ok=True)
    return settings
