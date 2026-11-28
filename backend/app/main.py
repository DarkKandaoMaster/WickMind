"""FastAPI 入口。

启动：在仓库根目录
  python -m uvicorn app.main:app --app-dir backend --reload --port 8000
"""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from .api.auth import router as auth_router
from .api.code import router as code_router
from .api.game import router as game_router
from .api.realtime import router as realtime_router
from .api.routes import router
from .auth.service import enforce_login
from .config import DATA_DIR, get_settings
from .db.base import init_db
from .packs.loader import default_pack_id, list_packs, load_catalog

log = logging.getLogger("wickmind")


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()
    if not settings.openai_api_key:
        log.warning("OPENAI_API_KEY 未设置（config/.env），对话接口会失败")
    init_db()
    for pack in list_packs():
        log.info(
            "课程包 %s（%s）：%d 章，%d 个知识点，%d 个学段，%d 本教材", pack.id, pack.name, len(pack.chapters),
            sum(len(c.topics) for c in pack.chapters), len(pack.profiles), len(pack.textbooks),
        )
    cat = load_catalog()
    log.info("学段目录：%d 个学段，默认课程包 %s；问题 %d 处", len(cat.stages), default_pack_id(), len(cat.problems))
    # 预加载本地 ASR 模型（后台线程，不阻塞启动）；K12 四个学段开语音，settings.toml 默认 asr_preload = false，
    # 比赛机器建议在 settings.local.toml 设 asr_preload = true
    if settings.speech.asr_preload:
        from .speech import asr

        asr.preload()
    yield


# 强制登录（阶段三）：全局依赖，/api/* 未登录 401，例外（health / auth / pack / code/info / media）见 auth.service.is_public_path
app = FastAPI(title="WickMind", lifespan=lifespan, dependencies=[Depends(enforce_login)])
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:3000", "http://127.0.0.1:3000"],
    allow_methods=["*"],
    allow_headers=["*"],
)
app.include_router(router)
app.include_router(auth_router)
app.include_router(code_router)
app.include_router(game_router)  # 游戏版：地图 / 场景 / 素材 / 配音 / 活动
app.include_router(realtime_router)  # 实时语音通话（WebSocket，自己鉴权）
# 生成器产出的文件（讲义 / 习题的 pptx、docx 等）
(DATA_DIR / "media").mkdir(parents=True, exist_ok=True)
app.mount("/api/media", StaticFiles(directory=DATA_DIR / "media"), name="media")
