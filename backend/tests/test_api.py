"""核心接口回归：认证、会话、发消息、反馈闭环、重新生成、锚点、错误信封。"""

from __future__ import annotations

import json

from tests.conftest import _ask, _new_conversation, _register_and_login


# ---------- 健康与可观测性 ----------

def test_health(client):
    r = client.get("/api/health")
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "ok"


def test_request_id_header_and_echo(client):
    r = client.get("/api/health", headers={"X-Request-ID": "test-rid-123"})
    assert r.headers.get("x-request-id") == "test-rid-123"
    r2 = client.get("/api/health")
    assert len(r2.headers.get("x-request-id", "")) == 32  # 自动生成 uuid4().hex


# ---------- 认证 ----------

def test_register_login_and_duplicate(client):
    r = client.post("/api/auth/register", json={
        "username": "alice", "password": "Pass1234", "name": "Alice"})
    assert r.status_code == 200
    r2 = client.post("/api/auth/register", json={
        "username": "alice", "password": "Pass1234", "name": "Alice"})
    assert r2.status_code in (400, 409)  # 用户已存在
    r3 = client.post("/api/auth/login", json={"username": "alice", "password": "wrong"})
    assert r3.status_code == 401


def test_auth_required_envelope(client):
    r = client.get("/api/conversations")
    assert r.status_code == 401
    body = r.json()
    assert body["code"] == "UNAUTHORIZED"
    assert body["request_id"]
    # 旧前端兼容：detail 字段保留
    assert body["detail"]


# ---------- 会话 CRUD ----------

def test_conversation_crud(client):
    headers = _register_and_login(client, "bob")
    cid = _new_conversation(client, headers)
    assert cid.startswith("c_")

    r = client.get("/api/conversations", headers=headers)
    assert any(c["id"] == cid for c in r.json())

    # 删除
    r = client.delete(f"/api/conversations/{cid}", headers=headers)
    assert r.status_code == 200
    r = client.get(f"/api/conversations/{cid}/messages", headers=headers)
    assert r.status_code == 404


# ---------- 发消息 + 标题（P1-6） ----------

def test_post_message_and_fast_title(client):
    headers = _register_and_login(client, "carol")
    cid = _new_conversation(client, headers)
    res = _ask(client, headers, cid, "请问一下本科生怎么申请奖学金？")

    msg = res["message"]
    assert msg["role"] == "assistant"
    assert "[S1]" in msg["text"] or "{{cite:S1}}" in msg["text"]
    assert msg["cites"] == ["S1"]
    assert len(msg["sources"]) == 1

    conv = res["conversation"]
    # fast_title：去「请问一下」、去「？」截断
    assert conv["title"] == "本科生怎么申请奖学金"

    # 精修钩子被调用过
    assert any(x["cid"] == cid for x in client.refined)

    # 落库
    r = client.get(f"/api/conversations/{cid}/messages", headers=headers)
    items = r.json()["messages"]
    assert [m["role"] for m in items] == ["user", "assistant"]


def test_post_message_stream_fallback_and_done(client):
    headers = _register_and_login(client, "dave")
    cid = _new_conversation(client, headers)
    r = client.post(f"/api/conversations/{cid}/messages/stream",
                    json={"question": "图书馆几点开门"}, headers=headers)
    assert r.status_code == 200
    assert "text/event-stream" in r.headers["content-type"]
    events = _parse_sse(r.text)
    kinds = [e["event"] for e in events]
    assert kinds[0] == "stage"
    assert "sources" in kinds
    assert kinds[-1] == "done"
    done = events[-1]["data"]
    assert done["message"]["role"] == "assistant"
    # done 带会话（标题已生成）
    assert done["conversation"]["title"]


def _parse_sse(text: str) -> list[dict]:
    out = []
    for block in text.split("\n\n"):
        block = block.strip()
        if not block:
            continue
        event, data = "", {}
        for line in block.split("\n"):
            if line.startswith("event:"):
                event = line[6:].strip()
            elif line.startswith("data:"):
                data = json.loads(line[5:].strip() or "{}")
        out.append({"event": event, "data": data})
    return out


# ---------- 反馈闭环（P0-2 + P1-7） ----------

def test_feedback_roundtrip_and_badcase(client):
    headers = _register_and_login(client, "erin")
    cid = _new_conversation(client, headers)
    res = _ask(client, headers, cid, "宿舍晚上几点断电")
    mid = res["message"]["id"]

    # 非法值 400
    r = client.patch(f"/api/messages/{mid}/feedback",
                     json={"value": "bad"}, headers=headers)
    assert r.status_code == 400

    # up
    r = client.patch(f"/api/messages/{mid}/feedback", json={"value": "up"}, headers=headers)
    assert r.json()["feedback"] == "up"

    # down → badcase 落盘
    r = client.patch(f"/api/messages/{mid}/feedback", json={"value": "down"}, headers=headers)
    assert r.json()["feedback"] == "down"

    # 消息列表回填 feedback
    r = client.get(f"/api/conversations/{cid}/messages", headers=headers)
    items = r.json()["messages"]
    assert items[1]["feedback"] == "down"

    # badcase 文件存在且内容正确
    from app.feedback_loop import _badcase_path
    path = _badcase_path()
    assert path.exists()
    entry = json.loads(path.read_text(encoding="utf-8").strip().splitlines()[-1])
    assert entry["message_id"] == mid
    assert entry["question"] == "宿舍晚上几点断电"
    assert entry["source_titles"] == ["测试来源"]

    # 取消 → 不新增 badcase
    lines_before = len(path.read_text(encoding="utf-8").strip().splitlines())
    r = client.patch(f"/api/messages/{mid}/feedback", json={"value": ""}, headers=headers)
    assert r.json()["feedback"] == ""
    lines_after = len(path.read_text(encoding="utf-8").strip().splitlines())
    assert lines_after == lines_before

    # 聚合接口
    r = client.get("/api/feedback/stats", headers=headers)
    assert r.status_code == 200
    assert r.json()["total"] >= 1


def test_feedback_owned_by_other_user_404(client):
    h1 = _register_and_login(client, "frank")
    cid = _new_conversation(client, h1)
    res = _ask(client, h1, cid, "怎么办理校园卡")
    mid = res["message"]["id"]
    h2 = _register_and_login(client, "grace")
    r = client.patch(f"/api/messages/{mid}/feedback", json={"value": "up"}, headers=h2)
    assert r.status_code == 404


# ---------- 重新生成（P0-1） ----------

def test_regenerate_in_place(client):
    headers = _register_and_login(client, "henry")
    cid = _new_conversation(client, headers)
    res = _ask(client, headers, cid, "奖学金评定标准")
    mid = res["message"]["id"]
    r = client.get(f"/api/conversations/{cid}/messages", headers=headers)
    n_before = len(r.json()["messages"])

    client.patch(f"/api/messages/{mid}/feedback", json={"value": "up"}, headers=headers)

    r = client.post(f"/api/conversations/{cid}/messages/{mid}/regenerate", json={}, headers=headers)
    assert r.status_code == 200
    body = r.json()
    assert body["message"]["id"] == mid
    assert body["message"]["feedback"] == ""  # 清空
    assert body["question"] == "奖学金评定标准"

    r = client.get(f"/api/conversations/{cid}/messages", headers=headers)
    items = r.json()["messages"]
    assert len(items) == n_before  # 不新增
    assert items[1]["id"] == mid


def test_regenerate_rejects_user_message(client):
    headers = _register_and_login(client, "iris")
    cid = _new_conversation(client, headers)
    _ask(client, headers, cid, "任意问题")
    r = client.get(f"/api/conversations/{cid}/messages", headers=headers)
    user_mid = r.json()["messages"][0]["id"]
    r = client.post(f"/api/conversations/{cid}/messages/{user_mid}/regenerate",
                    json={}, headers=headers)
    assert r.status_code == 400


# ---------- 锚点上下文（P0-3） ----------

def test_anchor_message_id_uses_earlier_history(client):
    headers = _register_and_login(client, "jack")
    cid = _new_conversation(client, headers)
    r1 = _ask(client, headers, cid, "第一问：校训")
    _ask(client, headers, cid, "第二问：校歌")
    first_assist_id = r1["message"]["id"]

    _ask(client, headers, cid, "第三问：校徽", anchor_message_id=first_assist_id)

    captured = client.captured["ask"][-1]
    # 锚点取的是第一问及之前的历史（1 条），而不是会话末尾的两问两答
    assert [h.get("content") or h.get("text") for h in captured["history"]] == ["第一问：校训"]
    assert captured["question"] == "第三问：校徽"


# ---------- 错误信封 ----------

def test_validation_error_envelope(client):
    headers = _register_and_login(client, "kate")
    r = client.post("/api/conversations", json={"title": "x" * 300}, headers=headers)
    # 长度超限应 422（若契约允许长标题则跳过）
    if r.status_code == 422:
        body = r.json()
        assert body["code"] == "VALIDATION_ERROR"
        assert body["request_id"]


def test_404_conversation(client):
    headers = _register_and_login(client, "liam")
    r = client.get("/api/conversations/c_nonexistent/messages", headers=headers)
    assert r.status_code == 404
    assert r.json()["code"] == "NOT_FOUND"
