"""可观测性基础设施：request_id 贯穿 + 统一错误信封 + 结构化日志（JSON Lines）。

三件事一起做才有意义：
1. 中间件给每个请求分配 request_id（或复用调用方传入的），塞进 ``request.state``，
   并在响应头回写，这样前端报错能给出一个可对日志的短码。
2. 统一异常处理器把 HTTPException / 参数校验错误 / 未捕获异常都转成
   ``{code, message, request_id, detail}``，同时保留 ``detail`` 兼容旧前端。
3. 访问日志与错误日志按行 JSON 写入文件，一行一事件，便于 grep/聚合。
"""

from __future__ import annotations

import json
import logging
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.middleware.base import BaseHTTPMiddleware

from .config import get_settings

settings = get_settings()

# HTTP 状态码 -> 机器可读错误码，前端按码分流（例如 401 跳登录、429 提示稍后重试）
STATUS_CODES = {
    400: "BAD_REQUEST",
    401: "UNAUTHORIZED",
    403: "FORBIDDEN",
    404: "NOT_FOUND",
    409: "CONFLICT",
    422: "VALIDATION_ERROR",
    429: "TOO_MANY_REQUESTS",
    500: "INTERNAL_ERROR",
    503: "SERVICE_UNAVAILABLE",
}

_logger = logging.getLogger("campus.access")
_logger.setLevel(getattr(logging, settings.log_level.upper(), logging.INFO))
_logger.propagate = False


def _ensure_log_sink() -> None:
    """挂一个 JSON 行文件 handler（重复调用安全），控制台保持原样不刷屏。"""
    if any(isinstance(h, logging.FileHandler) for h in _logger.handlers):
        return
    if not settings.log_dir:
        return
    log_path = Path(settings.log_dir)
    if not log_path.is_absolute():
        log_path = Path(__file__).resolve().parent.parent / settings.log_dir
    try:
        log_path.mkdir(parents=True, exist_ok=True)
    except OSError:
        return
    handler = logging.FileHandler(log_path / "app.log", encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(message)s"))
    _logger.addHandler(handler)


def _now_iso() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


def emit(event: str, **fields) -> None:
    """写一条结构化事件。字段顺序固定，方便人眼扫日志。"""
    _ensure_log_sink()
    payload = {"ts": _now_iso(), "event": event, **fields}
    try:
        _logger.info(json.dumps(payload, ensure_ascii=False, default=str))
    except Exception:
        pass


def get_request_id(request: Request) -> str:
    return getattr(request.state, "request_id", "") or ""


class RequestIDMiddleware(BaseHTTPMiddleware):
    """给每个请求打 request_id，记录访问日志与耗时。"""

    async def dispatch(self, request: Request, call_next):
        header = settings.request_id_header
        rid = request.headers.get(header) or uuid.uuid4().hex
        request.state.request_id = rid
        started = time.perf_counter()
        response = await call_next(request)
        elapsed_ms = round((time.perf_counter() - started) * 1000, 1)
        response.headers[header] = rid
        # 静态/健康检查不记访问日志，避免噪音
        if not request.url.path.startswith(("/api/health", "/favicon")):
            emit(
                "request",
                rid=rid,
                method=request.method,
                path=request.url.path,
                status=response.status_code,
                ms=elapsed_ms,
            )
        return response


def _envelope(status: int, message: str, rid: str, code: str | None = None, detail=None):
    body = {
        "code": code or STATUS_CODES.get(status, "ERROR"),
        "message": message,
        # detail 保留原始结构，兼容按 detail 读文案的旧前端
        "detail": message,
        "request_id": rid,
    }
    if detail is not None:
        body["errors"] = detail
    headers = {settings.request_id_header: rid} if rid else None
    return JSONResponse(status_code=status, content=body, headers=headers)


def install_observability(app: FastAPI) -> None:
    app.add_middleware(RequestIDMiddleware)

    @app.exception_handler(StarletteHTTPException)
    async def _http_error(request: Request, exc: StarletteHTTPException):
        rid = get_request_id(request)
        message = exc.detail if isinstance(exc.detail, str) else "请求失败"
        if exc.status_code >= 500:
            emit("error", rid=rid, status=exc.status_code, path=request.url.path, message=message)
        return _envelope(exc.status_code, message, rid)

    @app.exception_handler(RequestValidationError)
    async def _validation_error(request: Request, exc: RequestValidationError):
        rid = get_request_id(request)
        emit(
            "validation_error",
            rid=rid,
            path=request.url.path,
            errors=exc.errors()[:5],
        )
        return _envelope(
            422,
            "请求参数不合法",
            rid,
            "VALIDATION_ERROR",
            [
                {"loc": list(e.get("loc", [])), "msg": e.get("msg", "")}
                for e in exc.errors()[:5]
            ],
        )

    @app.exception_handler(Exception)
    async def _unhandled(request: Request, exc: Exception):
        rid = get_request_id(request)
        emit(
            "unhandled",
            rid=rid,
            path=request.url.path,
            exc=type(exc).__name__,
            message=str(exc)[:300],
        )
        return _envelope(500, "服务内部错误，请稍后重试", rid, "INTERNAL_ERROR")
