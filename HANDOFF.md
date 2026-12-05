# campus_rag_v2 公网部署交接文档

> 给接手部署的 Agent/工程师：以下信息自包含，可独立完成部署。

## 1. 项目是什么

「校园智能助手」问答系统：FastAPI 后端 + Next.js 前端，检索复用主链路 `campus_rag`
（Chroma 向量库 + bge-m3 嵌入 + 智谱 GLM 生成），支持引用溯源、阈值拒答、SSE 流式输出。

## 2. 代码位置

| 项 | 值 |
|---|---|
| GitHub 仓库（部署用） | `https://github.com/handan-77/hunnu-campus-rag.git` 分支 **main**（= campus_rag_v2 完整版，提交 08d9066） |
| 旧版备份 | 同仓库 `v1` 分支 |
| 主链路仓库（检索知识库） | `https://github.com/handan-77/campus_rag.git`（公开，内含 Chroma 知识库 `db/` 约 93MB，**models/ 不在仓库里**，bge-m3 需从 HF Hub 下载） |
| 本地工作目录 | `D:\01_工作\校园智能助手\campus_rag_v2`（含 backend/ frontend/ Dockerfile start.sh DEPLOY.md） |

## 3. 已就绪的部署文件（都在仓库根目录）

- `Dockerfile`：两阶段构建——node:22 构建前端 standalone → python:3.11-slim 运行时；装 backend + campus_rag 两份依赖；`git clone campus_rag` 到 `/app/campus_rag`；COPY 前端产物
- `start.sh`：双进程——`uvicorn app.main:app --host 127.0.0.1 --port 8000`（内部）+ `node server.js`（对外 PORT，默认 7860）
- `campus_rag.requirements.txt`：主链路依赖（langchain/langgraph/chromadb/sentence-transformers/torch CPU/rank-bm25/jieba/zhipuai 等）
- `frontend/next.config.ts`：`NEXT_PUBLIC_API_BASE` 为空时走同源，`rewrites` 把 `/api/*` 反代到容器内 8000；`NEXT_STANDALONE=1` 时启用 `output: "standalone"`

## 4. 运行时配置（环境变量）

| 变量 | 必填 | 说明 |
|---|---|---|
| `ZHIPU_API_KEY` | **必填** | 智谱 API key（open.bigmodel.cn 获取）；注入方式用平台的 Secret，不要写进镜像 |
| `CAMPUS_RAG_ROOT` | 容器内已写死 `/app/campus_rag` | 主链路根目录 |
| `PORT` | 默认 7860 | 对外端口 |
| `MODEL_RETRY_ATTEMPTS` / `MODEL_RETRY_BASE_DELAY` | 可选 | 默认 3 / 0.5 |
| bge-m3 模型 | 自动 | 首次启动从 HF Hub 下载约 2.3GB；**国内服务器必须加** `HF_ENDPOINT=https://hf-mirror.com` |
| Chroma 路径 | 相对路径 `./db` | retriever 里写死相对路径，进程 cwd 必须是 `/app/campus_rag`（engine.py 已 os.chdir，勿改工作目录逻辑） |

## 5. 资源需求（实测得出）

- 内存：**≥4GB**（bge-m3 加载 ~2.3GB + Chroma 索引 + torch）；2GB 会 OOM
- 磁盘：**≥10GB**（镜像 ~5GB + 模型 2.3GB + 知识库 0.1GB）
- 端口：对外 1 个即可（前端反代了 API，CORS 已免）
- 冷启动耗时：pip 装依赖 + clone ~10 分钟；首次启动下模型 2.3GB 视带宽 2-10 分钟

## 6. 启动命令（任选一种平台）

```bash
# 通用 Docker（服务器上）
git clone https://github.com/handan-77/hunnu-campus-rag.git && cd hunnu-campus-rag
docker build -t campus-rag .
docker run -d --name campus-rag -p 7860:7860 -e ZHIPU_API_KEY=<key> \
  -e HF_ENDPOINT=https://hf-mirror.com campus-rag
# 验证：curl http://127.0.0.1:7860 → 前端页面；curl http://127.0.0.1:7860/api/health → 后端
```

## 7. 验证清单

1. `GET /api/health` 返回 200
2. 首页/聊天页能打开；注册新账号 → 登录 → 提问 → 返回带引用的答案
3. SSE 流式：提问时答案逐字输出
4. 无来源问题应触发拒答（"证据不足"）而非编造

## 8. 已知坑（前一个 Agent 实测）

- 用户本地网络（长沙，无代理直连）只通 GitHub；huggingface.co / render / zeabur / sealos / ngrok 全被墙 → HF 免费层 2024 起也不含 Docker，别再尝试 HF Free
- Windows 本机 Git 凭据在凭据管理器（`git credential fill` 可取 gho_ token）
- HF 免费层 Docker 已收费 → 放弃；国内轻量服务器 2C4G（腾讯云/阿里云新用户 ¥99-112/年）为当前推荐方案
- 仓库不要重新 commit 大文件：`.next_build*/`、`backend/data/`（app.db 用户数据）、`_logs/` 已 gitignore，保持排除
- 主链路 repo 的 `db/chroma.sqlite3` 有本地运行后的未提交改动，部署用远端 main 版本即可

## 8.5 实际部署结果（2026-12-05）

- HF Spaces 路线已确认不可用：创建 Docker Space 返回 `402 Payment Required`，免费 cpu-basic 需 PRO 订阅
- 改用 **Cloudflare Tunnel 快速隧道**（免费、无账号），把本机 `127.0.0.1:3000` 映射为公网 HTTPS
- 公网地址：`https://maintain-amended-odds-tubes.trycloudflare.com`（快速隧道地址每次重启都会变）
- 验收：`/` 307→`/home`、`/login` 200、`/api/health` 返回 `{"status":"ok","engine":"campus_rag","chunks":3650}`；浏览器实测登录页表单与静态资源正常
- 启动方式：`powershell -ExecutionPolicy Bypass -File tools\start_tunnel.ps1 -Port 3000`（tools 目录在 `D:\01_工作\校园智能助手\tools`，不在本仓库内）
- 前置条件：本机后端 8000、前端 3000 必须处于运行状态；电脑关机或休眠则公网不可访问
- 如需固定域名：注册 Cloudflare 账号 + 自有域名，改用 named tunnel（`cloudflared tunnel create/login/route dns`）

## 9. 部署完成后待办

- 把公网地址告诉用户（发同学用）
- 用户数据是全新的：需重新注册、重新导入个人知识库（backend/data/app.db 未上传，故意为之）
- 可选加固：Caddy/Nginx 反代 + HTTPS、防火墙只开 7860、`CORS_ORIGINS` 按需收紧（当前单容器同源，可不设）
