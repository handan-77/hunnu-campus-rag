# 公网部署指南（GitHub → Hugging Face Spaces，免费）

## 架构

单 Docker 容器 = Next.js 前端（对外端口） + FastAPI 后端（容器内 8000），
前端 `/api/*` 通过 Next rewrites 同源反代到后端，无 CORS 问题。
后端启动时自动克隆 `github.com/handan-77/campus_rag`（含 Chroma 知识库），
bge-m3 嵌入模型首次启动从 HF Hub 下载（约 2.3GB）。

## 步骤（Hugging Face Spaces）

1. 打开 https://huggingface.co/new-space
   - Space name: `campus-rag`
   - SDK 选 **Docker** → Blank
   - Visibility: Public（免费 CPU）
2. Space → Settings → **Secrets** 添加：
   - `ZHIPU_API_KEY` = 你的智谱 key
3. 首次构建约 10-20 分钟（装 torch/chromadb + 克隆知识库）；
   首次**启动**还要下 2.3GB 模型，日志里看到 "Running on" 前请耐心等。
4. 完成后地址：`https://<你的用户名>-campus-rag.hf.space`

## 更新代码

push 到 GitHub 后，在 Space 页面手动点 "Sync repo"（或装 GitHub Action 自动同步）。

## 本地 Docker 验证（可选）

```powershell
docker build -t campus-rag .
docker run -p 7860:7860 -e ZHIPU_API_KEY=<你的key> campus-rag
# 打开 http://localhost:7860
```
