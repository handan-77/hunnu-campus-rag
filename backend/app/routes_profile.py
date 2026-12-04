"""个人中心接口：偏好开关、数据导出、操作日志、清空个人知识库。"""

from __future__ import annotations

import io
import json
import zipfile
from datetime import datetime
from urllib.parse import quote

from fastapi import APIRouter, Depends, Query
from fastapi.responses import StreamingResponse
from pydantic import BaseModel

from . import personal_kb
from .db import CST, connect, log
from .security import current_user

router = APIRouter(prefix="/api/profile", tags=["profile"])

DEFAULT_PREFERENCES = {
    "deep_think_default": True,
    "require_citation": True,
    "refuse_without_source": True,
    "isolate_personal_kb": True,
}
BOOLEAN_FIELDS = tuple(DEFAULT_PREFERENCES)


class PreferencesIn(BaseModel):
    deep_think_default: bool | None = None
    require_citation: bool | None = None
    refuse_without_source: bool | None = None
    isolate_personal_kb: bool | None = None


def _read_preferences(user_id: str) -> dict:
    with connect() as connection:
        row = connection.execute(
            "select * from preferences where user_id = ?", (user_id,)
        ).fetchone()
        if row is None:
            connection.execute(
                "insert into preferences (user_id) values (?)", (user_id,)
            )
            row = connection.execute(
                "select * from preferences where user_id = ?", (user_id,)
            ).fetchone()
    return {name: bool(row[name]) for name in BOOLEAN_FIELDS}


@router.get("/preferences")
def get_preferences(user: dict = Depends(current_user)):
    return _read_preferences(user["id"])


@router.patch("/preferences")
def update_preferences(body: PreferencesIn, user: dict = Depends(current_user)):
    changes = {
        key: value
        for key, value in body.model_dump().items()
        if value is not None
    }
    _read_preferences(user["id"])
    if changes:
        assignments = ", ".join(f"{key} = ?" for key in changes)
        with connect() as connection:
            connection.execute(
                f"update preferences set {assignments} where user_id = ?",
                (*[int(value) for value in changes.values()], user["id"]),
            )
        log(user["id"], "修改偏好", "、".join(changes))
    return _read_preferences(user["id"])


def _conversations_payload(user_id: str) -> list[dict]:
    with connect() as connection:
        conversations = connection.execute(
            "select * from conversations where user_id = ? order by created_at",
            (user_id,),
        ).fetchall()
        messages = connection.execute(
            """
            select m.* from messages m
            join conversations c on c.id = m.conversation_id
            where c.user_id = ?
            order by m.id
            """,
            (user_id,),
        ).fetchall()
    grouped: dict[str, list[dict]] = {}
    for row in messages:
        grouped.setdefault(row["conversation_id"], []).append(
            {
                "role": row["role"],
                "text": row["text"],
                "cites": json.loads(row["cites"] or "[]"),
                "sources": json.loads(row["sources"] or "[]"),
                "meta": row["meta"] or "",
                "created_at": row["created_at"],
            }
        )
    return [
        {
            "id": row["id"],
            "title": row["title"],
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
            "messages": grouped.get(row["id"], []),
        }
        for row in conversations
    ]


def _personal_payload(user_id: str) -> tuple[list[dict], list[dict]]:
    with connect() as connection:
        records = connection.execute(
            "select * from import_records where user_id = ? order by created_at",
            (user_id,),
        ).fetchall()
        chunks = connection.execute(
            """
            select c.record_id, c.speaker, c.happened_at, c.text, r.filename
            from personal_chunks c
            left join import_records r on r.id = c.record_id
            where c.user_id = ?
            order by c.rowid
            """,
            (user_id,),
        ).fetchall()
    import_records = [
        {
            "id": row["id"],
            "filename": row["filename"],
            "source_type": row["source_type"],
            "rows": row["rows"],
            "chunks": row["chunks"],
            "status": row["status"],
            "created_at": row["created_at"],
        }
        for row in records
    ]
    personal_chunks = [
        {
            "record_id": row["record_id"],
            "filename": row["filename"] or "",
            "speaker": row["speaker"],
            "happened_at": row["happened_at"],
            "text": row["text"],
        }
        for row in chunks
    ]
    return import_records, personal_chunks


@router.get("/export")
def export_data(user: dict = Depends(current_user)):
    conversations = _conversations_payload(user["id"])
    import_records, personal_chunks = _personal_payload(user["id"])

    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr(
            "对话记录.json",
            json.dumps(conversations, ensure_ascii=False, indent=2),
        )
        archive.writestr(
            "导入记录.json",
            json.dumps(import_records, ensure_ascii=False, indent=2),
        )
        archive.writestr(
            "个人知识库.json",
            json.dumps(personal_chunks, ensure_ascii=False, indent=2),
        )
    buffer.seek(0)

    stamp = datetime.now(CST).strftime("%Y%m%d_%H%M")
    filename = f"校园智能助手_数据导出_{stamp}.zip"
    log(user["id"], "导出数据", f"{len(conversations)} 个会话")
    headers = {
        "Content-Disposition": (
            f"attachment; filename=\"campus_assistant_{stamp}.zip\"; "
            f"filename*=UTF-8''{quote(filename)}"
        )
    }
    return StreamingResponse(buffer, media_type="application/zip", headers=headers)


@router.get("/logs")
def list_logs(
    limit: int = Query(default=50, ge=1, le=200),
    user: dict = Depends(current_user),
):
    with connect() as connection:
        rows = connection.execute(
            """
            select at, action, detail from logs
            where user_id = ?
            order by id desc limit ?
            """,
            (user["id"], limit),
        ).fetchall()
    return [
        {"at": row["at"], "action": row["action"], "detail": row["detail"]}
        for row in rows
    ]


@router.delete("/personal-kb")
def delete_personal_kb(user: dict = Depends(current_user)):
    removed = personal_kb.count_chunks(user["id"])
    personal_kb.clear(user["id"])
    log(user["id"], "删除个人知识库", f"{removed} 个片段")
    return {"ok": True, "removed_chunks": removed}
