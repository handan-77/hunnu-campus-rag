"""后端接口级测试夹具：临时 SQLite + mock 检索链路，全离线运行。

原则：
- DB 指向 pytest tmp_path，不碰真实 data/app.db
- engine.ask / ask_stream / warm_hybrid 全部替换为确定性假实现
- refine_title_async 替换为记录调用，不真调模型
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))

from fastapi.testclient import TestClient  # noqa: E402


@pytest.fixture()
def client(tmp_path, monkeypatch):
    """隔离环境下的 TestClient。"""
    from app import db

    monkeypatch.setattr(db, "DATA_DIR", tmp_path)
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "app.db")

    # badcase 日志也写到临时目录
    from app import config, feedback_loop

    settings = config.get_settings()
    monkeypatch.setattr(feedback_loop, "settings", settings)
    # pydantic v2 允许直接赋值（未开启 validate_assignment 时）
    settings.log_dir = str(tmp_path / "_logs")

    # mock 检索链路
    from app import engine

    captured = {"ask": [], "stream": []}

    def _fake_result(question: str, history, deep_think) -> dict:
        n = len(history or [])
        return {
            "answer": f"关于「{question}」的回答（历史 {n} 条） [S1]",
            "cites": ["S1"],
            "sources": [
                {
                    "id": "S1",
                    "title": "测试来源",
                    "meta": "校园知识库 · 官方原文",
                    "score": 0.9,
                    "excerpt": "测试片段",
                    "source_url": "",
                }
            ],
            "meta": "已检索 10 条 · 采信 1 条 · 引用校验通过 · 用时 1ms",
            "found": True,
            "latency_ms": 1,
            "thinking_steps": ["分析问题意图", "检索到 1 条来源"],
        }

    def fake_ask(question, *, history=None, profile=None, deep_think=True,
                 require_citation=True, refuse_without_source=True, extra_sources=None, **kw):
        captured["ask"].append({"question": question, "history": list(history or [])})
        return _fake_result(question, history, deep_think)

    def fake_ask_stream(question, *, on_stage=None, on_sources=None, on_delta=None,
                        history=None, profile=None, deep_think=True, require_citation=True,
                        refuse_without_source=True, extra_sources=None, **kw):
        captured["stream"].append({"question": question, "history": list(history or [])})
        if on_stage:
            on_stage("已识别问题意图")
        result = _fake_result(question, history, deep_think)
        if on_sources:
            on_sources(result["sources"], result["thinking_steps"])
        if on_delta:
            on_delta(result["answer"])
        return result

    monkeypatch.setattr(engine, "ask", fake_ask)
    monkeypatch.setattr(engine, "ask_stream", fake_ask_stream)
    monkeypatch.setattr(engine, "warm_hybrid", lambda: 0)
    monkeypatch.setattr(engine, "corpus_size", lambda: 0)

    # 标题精修不调模型，只记录
    from app import routes_chat, title

    refined = []
    monkeypatch.setattr(
        routes_chat,
        "refine_title_async",
        lambda cid, q, a, fb: refined.append({"cid": cid, "question": q, "fallback": fb}),
    )
    monkeypatch.setattr(title, "refine_title_async", lambda *a, **k: None)

    from app.main import app

    with TestClient(app) as c:
        c.captured = captured  # type: ignore[attr-defined]
        c.refined = refined  # type: ignore[attr-defined]
        yield c


def _register_and_login(client: TestClient, username: str = "tester", password: str = "Pass1234"):
    r = client.post("/api/auth/register", json={
        "username": username, "password": password, "name": "测试用户",
        "college": "文学院", "grade": "2024级", "student_id": "20240001",
    })
    assert r.status_code == 200, r.text
    r = client.post("/api/auth/login", json={"username": username, "password": password})
    assert r.status_code == 200, r.text
    token = r.json()["token"]
    return {"Authorization": f"Bearer {token}"}


def _new_conversation(client: TestClient, headers) -> str:
    r = client.post("/api/conversations", json={}, headers=headers)
    assert r.status_code == 200, r.text
    return r.json()["id"]


def _ask(client: TestClient, headers, cid: str, question: str, **extra) -> dict:
    r = client.post(f"/api/conversations/{cid}/messages",
                    json={"question": question, **extra}, headers=headers)
    assert r.status_code == 200, r.text
    return r.json()
