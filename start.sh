#!/bin/sh
# 同容器双进程：FastAPI(8000, 仅本机) + Next.js(PORT, 对外)
cd /app/backend
uvicorn app.main:app --host 127.0.0.1 --port 8000 &
UV_PID=$!
trap 'kill $UV_PID 2>/dev/null' EXIT

cd /app/web
HOSTNAME=0.0.0.0 PORT="${PORT:-7860}" node server.js
