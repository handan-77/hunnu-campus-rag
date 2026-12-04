---
title: HNUN Campus RAG
emoji: 🎓
colorFrom: blue
colorTo: indigo
sdk: docker
app_port: 7860
pinned: false
---

# HNUN Campus RAG 校园智能助手

FastAPI 后端 + Next.js 前端单容器部署，检索复用 `campus_rag` 主链路（Chroma 向量库 + bge-m3 + 智谱 GLM），
支持引用溯源、阈值拒答与 SSE 流式输出。

## 运行配置

| 变量 | 说明 |
|---|---|
| `ZHIPU_API_KEY` | 必填，在 Space 的 Settings → Secrets 中配置 |
| `PORT` | 默认 7860，与 `app_port` 一致 |

首次启动会从 HF Hub 下载 bge-m3（约 2.3GB），冷启动较慢属正常现象。
