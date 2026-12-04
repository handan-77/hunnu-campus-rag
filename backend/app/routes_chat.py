"""会话与消息路由：聊天记录真实落库，回答走 campus_rag 检索链路。"""

from __future__ import annotations

import json
import queue
import threading

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from . import engine, personal_kb
from .db import connect, conversation_group, log, new_id, now_text
from .feedback_loop import badcase_stats, record_feedback
from .security import current_user
from .title import fast_title, refine_title_async

router = APIRouter(prefix="/api", tags=["chat"])

DEFAULT_TITLE = "新对话"
HISTORY_LIMIT = 6


class ConversationIn(BaseModel):
    title: str | None = None


class MessageIn(BaseModel):
    question: str = Field(min_length=1, max_length=500)
    deep_think: bool | None = None
    # 追问锚点：以该 assistant 消息之前的历史作为上下文，避免多轮串题（P0-3）
    anchor_message_id: int | None = None


class FeedbackIn(BaseModel):
    # "up" / "down" / ""（取消）
    value: str = Field(default="", max_length=8)


def _preferences(user_id: str) -> dict:
    with connect() as connection:
        row = connection.execute(
            "select * from preferences where user_id = ?", (user_id,)
        ).fetchone()
    if row is None:
        return {
            "deep_think_default": True,
            "require_citation": True,
            "refuse_without_source": True,
            "isolate_personal_kb": True,
        }
    return {
        "deep_think_default": bool(row["deep_think_default"]),
        "require_citation": bool(row["require_citation"]),
        "refuse_without_source": bool(row["refuse_without_source"]),
        "isolate_personal_kb": bool(row["isolate_personal_kb"]),
    }


def _require_conversation(connection, conversation_id: str, user_id: str):
    row = connection.execute(
        "select * from conversations where id = ? and user_id = ?",
        (conversation_id, user_id),
    ).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="会话不存在")
    return row


def _conversation_payload(row) -> dict:
    keys = row.keys()
    return {
        "id": row["id"],
        "title": row["title"],
        "group": conversation_group(row["updated_at"]),
        "updated_at": row["updated_at"],
        "source_count": row["source_count"] if "source_count" in keys else 0,
        "pinned": bool(row["pinned"]) if "pinned" in keys else False,
        "archived": bool(row["archived"]) if "archived" in keys else False,
    }


def _message_payload(row, keys=None) -> dict:
    keys = keys if keys is not None else row.keys()
    return {
        "id": row["id"],
        "role": row["role"],
        "text": row["text"],
        "cites": json.loads(row["cites"] or "[]"),
        "sources": json.loads(row["sources"] or "[]"),
        "meta": row["meta"] or "",
        "retrieval_meta": (
            json.loads(row["retrieval_meta"])
            if "retrieval_meta" in keys and row["retrieval_meta"]
            else None
        ),
        "thinking_steps": (
            json.loads(row["thinking_steps"])
            if "thinking_steps" in keys and row["thinking_steps"]
            else []
        ),
        "feedback": (row["feedback"] or "") if "feedback" in keys else "",
    }


def _history(connection, conversation_id: str, before_id: int | None) -> list[dict]:
    """取上下文历史。

    before_id 给定时取该消息之前（不含）的最近 HISTORY_LIMIT 条，否则取会话末尾。
    这样「对第 N 条回答重新生成/追问」用的是它自己的前文，而不是整个会话的最后几轮。
    """
    if before_id is None:
        rows = connection.execute(
            "select role, text from messages where conversation_id = ? order by id desc limit ?",
            (conversation_id, HISTORY_LIMIT),
        ).fetchall()
    else:
        rows = connection.execute(
            "select role, text from messages where conversation_id = ? and id < ? order by id desc limit ?",
            (conversation_id, before_id, HISTORY_LIMIT),
        ).fetchall()
    return [{"role": row["role"], "content": row["text"]} for row in reversed(rows)]


def _personal_sources(user: dict, question: str, preferences: dict) -> list[dict]:
    return (
        personal_kb.search(user["id"], question)
        if preferences["isolate_personal_kb"]
        else []
    )


def _profile(user: dict) -> dict:
    return {"college": user.get("college"), "grade": user.get("grade")}


def _answer(
    user: dict,
    question: str,
    history: list[dict],
    deep_think: bool,
    preferences: dict,
) -> dict:
    """跑一次检索+生成（整段），返回 assistant 消息体（不含 id/时间）。"""
    try:
        result = engine.ask(
            question,
            history=history,
            profile=_profile(user),
            deep_think=deep_think,
            require_citation=preferences["require_citation"],
            refuse_without_source=preferences["refuse_without_source"],
            extra_sources=_personal_sources(user, question, preferences),
        )
    except Exception as exc:  # 检索链路异常要让用户看到原因，而不是静默空白
        raise HTTPException(status_code=503, detail=f"检索服务异常：{type(exc).__name__}") from exc
    return _assistant_payload(question, result)


def _assistant_payload(question: str, result: dict) -> dict:
    stamp = now_text()
    # 检索元数据：只存摘要/来源标题/时间/引用数，不存完整思维链
    retrieval_meta = {
        "summary": (result["meta"] or "")[:160],
        "query": question,
        "at": stamp,
        "source_titles": [s.get("title", "") for s in result["sources"][:5]],
        "cite_count": len(result["cites"]),
    }
    return {
        "role": "assistant",
        "text": result["answer"],
        "cites": result["cites"],
        "sources": result["sources"],
        "meta": result["meta"],
        "retrieval_meta": retrieval_meta,
        "thinking_steps": result.get("thinking_steps") or [],
        "feedback": "",
    }


def _conversation_with_count(connection, conversation_id: str):
    return connection.execute(
        """
        select c.*, (
            select coalesce(sum(json_array_length(m.sources)), 0)
            from messages m
            where m.conversation_id = c.id and m.role = 'assistant'
        ) as source_count
        from conversations c where c.id = ?
        """,
        (conversation_id,),
    ).fetchone()


def _save_turn(
    connection,
    conversation_id: str,
    question: str,
    assistant_message: dict,
    stamp: str,
    title_candidate: bool,
) -> None:
    connection.execute(
        """
        insert into messages (conversation_id, role, text, cites, sources, meta, created_at)
        values (?, 'user', ?, '[]', '[]', '', ?)
        """,
        (conversation_id, question, stamp),
    )
    cursor = connection.execute(
        """
        insert into messages
            (conversation_id, role, text, cites, sources, meta, retrieval_meta, thinking_steps, created_at)
        values (?, 'assistant', ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            conversation_id,
            assistant_message["text"],
            json.dumps(assistant_message["cites"], ensure_ascii=False),
            json.dumps(assistant_message["sources"], ensure_ascii=False),
            assistant_message["meta"],
            json.dumps(assistant_message["retrieval_meta"], ensure_ascii=False),
            json.dumps(assistant_message["thinking_steps"], ensure_ascii=False),
            stamp,
        ),
    )
    assistant_message["id"] = cursor.lastrowid
    if title_candidate:
        # P1-6：规则版标题（去客套/截首句/限长），随后异步精修
        connection.execute(
            "update conversations set title = ?, updated_at = ? where id = ?",
            (fast_title(question), stamp, conversation_id),
        )
    else:
        connection.execute(
            "update conversations set updated_at = ? where id = ?",
            (stamp, conversation_id),
        )


@router.get("/conversations")
def list_conversations(include_archived: bool = False, user: dict = Depends(current_user)):
    sql = """
        select c.*, (
            select coalesce(sum(json_array_length(m.sources)), 0)
            from messages m
            where m.conversation_id = c.id and m.role = 'assistant'
        ) as source_count
        from conversations c
        where c.user_id = ? {arch}
        order by c.pinned desc, c.updated_at desc
    """
    arch = "" if include_archived else "and c.archived = 0"
    with connect() as connection:
        rows = connection.execute(sql.format(arch=arch), (user["id"],)).fetchall()
    return [_conversation_payload(row) for row in rows]


@router.post("/conversations")
def create_conversation(body: ConversationIn, user: dict = Depends(current_user)):
    conversation_id = new_id("c")
    stamp = now_text()
    title = (body.title or DEFAULT_TITLE).strip() or DEFAULT_TITLE
    with connect() as connection:
        connection.execute(
            """
            insert into conversations (id, user_id, title, created_at, updated_at)
            values (?, ?, ?, ?, ?)
            """,
            (conversation_id, user["id"], title, stamp, stamp),
        )
        row = connection.execute(
            "select * from conversations where id = ?", (conversation_id,)
        ).fetchone()
    return _conversation_payload(row)


@router.get("/conversations/{conversation_id}/messages")
def get_messages(conversation_id: str, user: dict = Depends(current_user)):
    with connect() as connection:
        conversation = _require_conversation(connection, conversation_id, user["id"])
        rows = connection.execute(
            "select * from messages where conversation_id = ? order by id",
            (conversation_id,),
        ).fetchall()
    keys = rows[0].keys() if rows else []
    return {
        "id": conversation["id"],
        "title": conversation["title"],
        "messages": [_message_payload(row, keys) for row in rows],
    }


@router.delete("/conversations/{conversation_id}")
def delete_conversation(conversation_id: str, user: dict = Depends(current_user)):
    with connect() as connection:
        _require_conversation(connection, conversation_id, user["id"])
        connection.execute("delete from messages where conversation_id = ?", (conversation_id,))
        connection.execute("delete from conversations where id = ?", (conversation_id,))
    log(user["id"], "删除会话", conversation_id)
    return {"ok": True}


@router.post("/conversations/{conversation_id}/messages")
def send_message(
    conversation_id: str, body: MessageIn, user: dict = Depends(current_user)
):
    with connect() as connection:
        conversation = _require_conversation(connection, conversation_id, user["id"])
        history = _history(connection, conversation_id, body.anchor_message_id)

    preferences = _preferences(user["id"])
    deep_think = (
        preferences["deep_think_default"] if body.deep_think is None else body.deep_think
    )
    assistant_message = _answer(user, body.question, history, deep_think, preferences)

    stamp = now_text()
    auto_title = fast_title(body.question)
    with connect() as connection:
        _save_turn(
            connection,
            conversation_id,
            body.question,
            assistant_message,
            stamp,
            conversation["title"] == DEFAULT_TITLE,
        )
        updated = _conversation_with_count(connection, conversation_id)

    if conversation["title"] == DEFAULT_TITLE:
        refine_title_async(
            conversation_id, body.question, assistant_message["text"], auto_title
        )

    log(user["id"], "提问", f"{conversation_id} · 采信 {len(assistant_message['sources'])} 条")
    return {"message": assistant_message, "conversation": _conversation_payload(updated)}


def _sse(event: str, data: dict) -> str:
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


@router.post("/conversations/{conversation_id}/messages/stream")
def send_message_stream(
    conversation_id: str, body: MessageIn, user: dict = Depends(current_user)
):
    """SSE 流式回答（P1-5）。

    事件序列：stage* → sources → delta* → done。done 携带与整段接口完全一致的
    message/conversation，前端据此校准最终状态（引用校验后的文本以 done 为准）。
    出错时发 event: error，前端退化为提示，不静默空白。
    """
    with connect() as connection:
        conversation = _require_conversation(connection, conversation_id, user["id"])
        history = _history(connection, conversation_id, body.anchor_message_id)

    preferences = _preferences(user["id"])
    deep_think = (
        preferences["deep_think_default"] if body.deep_think is None else body.deep_think
    )
    profile = _profile(user)
    personal_sources = _personal_sources(user, body.question, preferences)
    title_candidate = conversation["title"] == DEFAULT_TITLE

    def generate():
        events: queue.Queue = queue.Queue()
        holder: dict = {}

        def on_stage(text: str) -> None:
            events.put(("stage", {"text": text}))

        def on_sources(sources, thinking) -> None:
            events.put(("sources", {"sources": sources, "thinking_steps": thinking}))

        def on_delta(text: str) -> None:
            if text == "\u0000RESET\u0000":
                events.put(("reset", {}))
            else:
                events.put(("delta", {"text": text}))

        def worker() -> None:
            try:
                holder["result"] = engine.ask_stream(
                    body.question,
                    history=history,
                    profile=profile,
                    deep_think=deep_think,
                    require_citation=preferences["require_citation"],
                    refuse_without_source=preferences["refuse_without_source"],
                    extra_sources=personal_sources,
                    on_stage=on_stage,
                    on_sources=on_sources,
                    on_delta=on_delta,
                )
            except Exception as exc:  # noqa: BLE001
                holder["error"] = exc
            finally:
                events.put(("__end__", {}))

        threading.Thread(target=worker, daemon=True).start()

        while True:
            kind, payload = events.get()
            if kind == "__end__":
                break
            if kind == "reset":
                yield _sse("reset", payload)
            else:
                yield _sse(kind, payload)

        if "error" in holder:
            exc = holder["error"]
            yield _sse(
                "error",
                {"message": f"检索服务异常：{type(exc).__name__}", "request_id": ""},
            )
            return

        result = holder.get("result") or {}
        assistant_message = _assistant_payload(body.question, result)
        stamp = now_text()
        with connect() as connection:
            _save_turn(
                connection,
                conversation_id,
                body.question,
                assistant_message,
                stamp,
                title_candidate,
            )
            updated = _conversation_with_count(connection, conversation_id)
        if title_candidate:
            refine_title_async(
                conversation_id,
                body.question,
                assistant_message["text"],
                fast_title(body.question),
            )
        log(
            user["id"],
            "提问(流式)",
            f"{conversation_id} · 采信 {len(assistant_message['sources'])} 条",
        )
        yield _sse(
            "done",
            {
                "message": assistant_message,
                "conversation": _conversation_payload(updated),
            },
        )

    return StreamingResponse(
        generate(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
            "Connection": "keep-alive",
        },
    )


@router.post("/conversations/{conversation_id}/messages/{message_id}/regenerate")
def regenerate_message(
    conversation_id: str, message_id: int, user: dict = Depends(current_user)
):
    """原地重新生成某条回答（真·重新生成，P0-1）。

    取该回答对应的用户提问 + 该提问之前的历史重跑一次，就地覆盖原回答；
    不会新增消息，也不会打乱会话结构。支持对历史任意一条回答重试。
    """
    with connect() as connection:
        _require_conversation(connection, conversation_id, user["id"])
        target = connection.execute(
            "select * from messages where id = ? and conversation_id = ?",
            (message_id, conversation_id),
        ).fetchone()
        if target is None:
            raise HTTPException(status_code=404, detail="消息不存在")
        if target["role"] != "assistant":
            raise HTTPException(status_code=400, detail="只能重新生成助手回答")
        question_row = connection.execute(
            "select id, text from messages where conversation_id = ? and role = 'user' and id < ? order by id desc limit 1",
            (conversation_id, message_id),
        ).fetchone()
        if question_row is None:
            raise HTTPException(status_code=400, detail="该回答没有对应的提问")
        history = _history(connection, conversation_id, question_row["id"])

    preferences = _preferences(user["id"])
    deep_think = preferences["deep_think_default"]
    fresh = _answer(user, question_row["text"], history, deep_think, preferences)

    stamp = now_text()
    with connect() as connection:
        connection.execute(
            """
            update messages
               set text = ?, cites = ?, sources = ?, meta = ?, retrieval_meta = ?,
                   thinking_steps = ?, feedback = '', created_at = ?
             where id = ?
            """,
            (
                fresh["text"],
                json.dumps(fresh["cites"], ensure_ascii=False),
                json.dumps(fresh["sources"], ensure_ascii=False),
                fresh["meta"],
                json.dumps(fresh["retrieval_meta"], ensure_ascii=False),
                json.dumps(fresh["thinking_steps"], ensure_ascii=False),
                stamp,
                message_id,
            ),
        )
        connection.execute(
            "update conversations set updated_at = ? where id = ?",
            (stamp, conversation_id),
        )
        updated = _conversation_with_count(connection, conversation_id)
        row = connection.execute("select * from messages where id = ?", (message_id,)).fetchone()

    log(user["id"], "重新生成", f"{conversation_id} · msg {message_id}")
    return {
        "message": _message_payload(row),
        "question": question_row["text"],
        "conversation": _conversation_payload(updated),
    }


@router.patch("/messages/{message_id}/feedback")
def set_feedback(message_id: int, body: FeedbackIn, user: dict = Depends(current_user)):
    """有用/没用落库（P0-2）。value 传空字符串表示取消。"""
    value = (body.value or "").strip().lower()
    if value not in ("", "up", "down"):
        raise HTTPException(status_code=400, detail="feedback 只能是 up / down / 空")
    with connect() as connection:
        row = connection.execute(
            """
            select m.id, m.conversation_id from messages m
            join conversations c on c.id = m.conversation_id
            where m.id = ? and c.user_id = ?
            """,
            (message_id, user["id"]),
        ).fetchone()
        if row is None:
            raise HTTPException(status_code=404, detail="消息不存在")
        connection.execute("update messages set feedback = ? where id = ?", (value, message_id))
    # P1-7：点「没用」沉淀为 badcase，供检索质量离线复盘
    record_feedback(message_id, row["conversation_id"], user["id"], value)
    return {"ok": True, "id": message_id, "feedback": value}


@router.get("/feedback/stats")
def feedback_stats(user: dict = Depends(current_user)):
    """badcase 聚合：总数与高频提问（P1-7）。"""
    return badcase_stats()
