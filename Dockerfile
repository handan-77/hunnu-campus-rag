# ---- 单容器部署：Next.js(前端) + FastAPI(后端) ----
# 适用于 Hugging Face Spaces (Docker) / Render / 任意支持 Docker 的平台
# 后端启动时从 GitHub 克隆 campus_rag 主链路（Chroma 知识库），
# bge-m3 嵌入模型首次启动时从 HF Hub 自动下载（约 2.3GB，耐心等待）。

# ---------- Stage 1: 构建前端 ----------
FROM node:22-slim AS web
WORKDIR /build/frontend
COPY frontend/package.json frontend/package-lock.json* ./
RUN npm ci || npm install
COPY frontend ./
# NEXT_PUBLIC_API_BASE 为空 → 前端走同源相对路径 /api/*（由 Next rewrites 反代）
ENV NEXT_PUBLIC_API_BASE=""
ENV NEXT_STANDALONE=1
ENV NEXT_TELEMETRY_DISABLED=1
RUN npm run build

# ---------- Stage 2: 运行时 ----------
FROM python:3.11-slim
ENV PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    HF_HOME=/app/hf \
    NEXT_TELEMETRY_DISABLED=1

# git 用于克隆 campus_rag 主链路
RUN apt-get update && apt-get install -y --no-install-recommends git curl && \
    rm -rf /var/lib/apt/lists/*

WORKDIR /app

# Python 依赖：v2 后端 + campus_rag 主链路
COPY backend/requirements.txt /app/backend/requirements.txt
COPY campus_rag.requirements.txt /app/campus_rag.requirements.txt
RUN pip install -r /app/backend/requirements.txt && \
    pip install -r /app/campus_rag.requirements.txt

# 克隆主链路（含 Chroma 知识库 db/）
RUN git clone --depth 1 https://github.com/handan-77/campus_rag.git /app/campus_rag

# v2 后端代码
COPY backend /app/backend

# 前端 standalone 产物
COPY --from=web /build/frontend/.next/standalone /app/web
COPY --from=web /build/frontend/.next/static /app/web/.next/static
COPY --from=web /build/frontend/public /app/web/public

# 环境变量默认值（部署平台可覆盖；ZHIPU_API_KEY 必须以 Secret 方式注入）
ENV CAMPUS_RAG_ROOT=/app/campus_rag \
    CORS_ORIGINS="" \
    PORT=7860

COPY start.sh /app/start.sh
RUN chmod +x /app/start.sh

EXPOSE 7860
CMD ["/app/start.sh"]
