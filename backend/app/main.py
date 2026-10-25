"""FastAPI 入口。

启动：在仓库根目录
  D:/Programs/DevEnvironments/Anaconda/anaconda3/envs/myenv/python.exe -m uvicorn app.main:app --app-dir backend --reload --port 8000
"""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from .api.assignments import router as assignments_router
from .api.auth import router as auth_router
from .api.code import router as code_router
from .api.live import router as live_router
from .api.routes import router
from .api.teacher import router as teacher_router
from .auth.service import enforce_login
from .config import DATA_DIR, get_settings
from .db.base import init_db
from .packs.loader import get_active_pack

log = logging.getLogger("wickmind")


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()
    if not settings.openai_api_key:
        log.warning("OPENAI_API_KEY 未设置（config/.env），对话接口会失败")
    init_db()
    pack = get_active_pack()
    log.info("课程包 %s（%s）：%d 章，%d 个知识点", pack.id, pack.name, len(pack.chapters), sum(len(c.topics) for c in pack.chapters))
    # 预加载本地 ASR 模型（后台线程，不阻塞启动）；数据结构版不开语音，settings.toml 默认 asr_preload = false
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
app.include_router(assignments_router)
app.include_router(teacher_router)
app.include_router(live_router)  # 课堂 /api/live（课堂版 §B）
# 生成器产出的文件（讲义 / 习题的 pptx、docx 等）
(DATA_DIR / "media").mkdir(parents=True, exist_ok=True)
app.mount("/api/media", StaticFiles(directory=DATA_DIR / "media"), name="media")
