"""校园智能助手后端：认证、会话持久化、检索溯源。

检索与拒答一律走 ``campus_rag`` 主链路（见 ``app/engine.py``），本服务只负责
业务外壳。启动：在 backend 目录执行
    python -m uvicorn app.main:app --reload --port 8000
"""

from __future__ import annotations

import threading
import time
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

from . import engine
from .config import get_settings
from .db import init_db
from .observability import install_observability
from .routes_auth import router as auth_router
from .routes_chat import router as chat_router
from .routes_import import router as import_router
from .routes_kb import router as kb_router
from .routes_profile import router as profile_router
from .routes_extra import router as extra_router


def _warm_hybrid_index() -> None:
    try:
        engine.warm_hybrid()
    except Exception:
        pass


@asynccontextmanager
async def lifespan(_: FastAPI):
    init_db()
    threading.Thread(target=_warm_hybrid_index, daemon=True).start()
    yield


_settings = get_settings()

app = FastAPI(
    title=_settings.app_title,
    version=_settings.app_version,
    description=_settings.app_description,
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=_settings.cors_origins_list,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=[_settings.request_id_header],
)

# request_id 贯穿 + 统一错误信封 + 结构化日志
install_observability(app)

app.include_router(auth_router)
app.include_router(chat_router)
app.include_router(import_router)
app.include_router(kb_router)
app.include_router(profile_router)
app.include_router(extra_router)


class ChatIn(BaseModel):
    """旧版演示入口，保留以便前端逐页迁移，新页面请用 /api/conversations。"""

    question: str = Field(min_length=1, max_length=500)
    top_k: int = Field(default=3, ge=1, le=8)


@app.get("/")
def root():
    return {
        "name": "校园智能助手 API",
        "version": "0.2.0",
        "engine": "campus_rag",
        "endpoints": [
            "/api/health",
            "/api/auth/register",
            "/api/auth/login",
            "/api/conversations",
            "/api/import/preview",
            "/api/kb/stats",
            "/api/profile/preferences",
            "/api/chat",
        ],
    }


@app.get("/api/health")
def health():
    try:
        chunks = engine.corpus_size()
        return {"status": "ok", "engine": "campus_rag", "chunks": chunks}
    except Exception as exc:
        return {"status": "degraded", "engine": "campus_rag", "error": str(exc)}


@app.post("/api/chat")
def chat(body: ChatIn):
    started = time.perf_counter()
    result = engine.ask(body.question, deep_think=body.top_k > 3)
    elapsed = int((time.perf_counter() - started) * 1000)
    return {
        "answer": result["answer"],
        "sources": result["sources"],
        "meta": result["meta"].replace(
            f"用时 {result['latency_ms']}ms", f"用时 {elapsed}ms"
        ),
        "found": result["found"],
    }
