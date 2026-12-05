"""导入路由：预览、确认导入、记录列表、删除。

真解析只对 CSV / TXT / Markdown 生效，解析结果写个人知识库
（``personal_chunks`` 表），不写校园 Chroma 集合，删除记录可整条回滚。
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile

from . import importer, personal_kb
from .db import connect, log, new_id, now_text
from .security import current_user

router = APIRouter(prefix="/api/import", tags=["import"])

SAMPLE_SIZE = 5


async def _read_upload(file: UploadFile) -> tuple[bytes, str]:
    raw = await file.read()
    return raw, importer.safe_name(file.filename)


def _record_payload(row) -> dict:
    return {
        "id": row["id"],
        "filename": row["filename"],
        "source_type": row["source_type"],
        "rows": row["rows"],
        "chunks": row["chunks"],
        "status": row["status"],
        "created_at": row["created_at"],
    }


@router.post("/preview")
async def preview(
    file: UploadFile = File(...),
    source_type: str = Form(default="auto"),
    user: dict = Depends(current_user),
):
    raw, filename = await _read_upload(file)
    try:
        result = importer.parse(raw, filename, source_type)
    except importer.ParseError as exc:
        raise HTTPException(status_code=400, detail=exc.display()) from exc

    with connect() as connection:
        duplicated = connection.execute(
            "select 1 from import_records where user_id = ? and sha256 = ?",
            (user["id"], importer.digest(raw)),
        ).fetchone()

    warnings = list(result.warnings)
    if duplicated:
        warnings.append("这个文件之前已经导入过，再次导入不会重复保存")

    sample = [
        {
            "speaker": row["speaker"],
            "time": row["time"],
            "text": row["text"][:120],
        }
        for row in result.rows[:SAMPLE_SIZE]
    ]
    return {
        "source_type": result.source_type,
        "rows": len(result.rows),
        "detected_columns": result.detected_columns,
        "sample": sample,
        "warnings": warnings,
    }


@router.post("/commit")
async def commit(
    file: UploadFile = File(...),
    source_type: str = Form(default="auto"),
    consent: bool = Form(default=False),
    user: dict = Depends(current_user),
):
    if not consent:
        raise HTTPException(status_code=400, detail="需勾选授权说明后才能导入")

    raw, filename = await _read_upload(file)
    try:
        result = importer.parse(raw, filename, source_type)
    except importer.ParseError as exc:
        raise HTTPException(status_code=400, detail=exc.display()) from exc

    sha = importer.digest(raw)
    with connect() as connection:
        existing = connection.execute(
            "select * from import_records where user_id = ? and sha256 = ?",
            (user["id"], sha),
        ).fetchone()
    if existing is not None:
        return {
            "record_id": existing["id"],
            "filename": existing["filename"],
            "rows": existing["rows"],
            "chunks": existing["chunks"],
            "status": existing["status"],
            "created_at": existing["created_at"],
            "duplicated": True,
        }

    chunks = importer.chunk_rows(result.rows)
    try:
        vectors = personal_kb.build_vectors(chunks)
    except Exception as exc:  # 没有向量就没法召回，宁可失败也不假装成功
        raise HTTPException(
            status_code=503, detail=f"个人知识库向量化失败：{type(exc).__name__}"
        ) from exc

    record_id = new_id("imp")
    stamp = now_text()
    chunk_ids = [new_id("pc") for _ in chunks]
    with connect() as connection:
        connection.executemany(
            """
            insert into personal_chunks (id, user_id, record_id, speaker, happened_at, text)
            values (?, ?, ?, ?, ?, ?)
            """,
            [
                (
                    chunk_id,
                    user["id"],
                    record_id,
                    chunk["speaker"],
                    chunk["happened_at"],
                    chunk["text"],
                )
                for chunk_id, chunk in zip(chunk_ids, chunks)
            ],
        )
        connection.executemany(
            "insert into personal_vectors (chunk_id, user_id, dimension, vector) values (?, ?, ?, ?)",
            [
                (chunk_id, user["id"], len(vector) // 4, vector)
                for chunk_id, vector in zip(chunk_ids, vectors)
            ],
        )
        connection.execute(
            """
            insert into import_records
            (id, user_id, filename, source_type, rows, chunks, status, sha256, created_at)
            values (?, ?, ?, ?, ?, ?, 'done', ?, ?)
            """,
            (
                record_id,
                user["id"],
                filename,
                result.source_type,
                len(result.rows),
                len(chunks),
                sha,
                stamp,
            ),
        )

    log(user["id"], "导入文件", f"{filename} · {len(result.rows)} 条 · {len(chunks)} 个片段")
    return {
        "record_id": record_id,
        "filename": filename,
        "source_type": result.source_type,
        "rows": len(result.rows),
        "chunks": len(chunks),
        "status": "done",
        "created_at": stamp,
        "duplicated": False,
    }


@router.post("/text")
async def import_text(
    payload: dict,
    user: dict = Depends(current_user),
):
    """剪贴板 / 手动粘贴文本导入：与文件导入同一套解析-切片-向量化链路。"""
    text = (payload.get("text") or "").strip()
    raw_title = (payload.get("title") or "").strip()
    if raw_title:
        title = importer.safe_name(raw_title)
    else:
        first_line = next((line.strip(" ·•#\t") for line in text.splitlines() if line.strip()), "")
        title = first_line[:30] or "剪贴板文本"
    if not text:
        raise HTTPException(status_code=400, detail="文本内容为空，请先粘贴聊天记录或笔记")
    if len(text) > 500_000:
        raise HTTPException(status_code=400, detail="文本超过 50 万字符上限，请分批导入")

    raw = text.encode("utf-8")
    try:
        result = importer.parse(raw, f"{title}.txt", "txt")
    except importer.ParseError as exc:
        raise HTTPException(status_code=400, detail=exc.display()) from exc

    sha = importer.digest(raw)
    with connect() as connection:
        existing = connection.execute(
            "select * from import_records where user_id = ? and sha256 = ?",
            (user["id"], sha),
        ).fetchone()
    if existing is not None:
        return {
            "record_id": existing["id"],
            "filename": existing["filename"],
            "rows": existing["rows"],
            "chunks": existing["chunks"],
            "status": existing["status"],
            "created_at": existing["created_at"],
            "duplicated": True,
        }

    chunks = importer.chunk_rows(result.rows)
    try:
        vectors = personal_kb.build_vectors(chunks)
    except Exception as exc:
        raise HTTPException(
            status_code=503, detail=f"个人知识库向量化失败：{type(exc).__name__}"
        ) from exc

    record_id = new_id("imp")
    stamp = now_text()
    chunk_ids = [new_id("pc") for _ in chunks]
    with connect() as connection:
        connection.executemany(
            """
            insert into personal_chunks (id, user_id, record_id, speaker, happened_at, text)
            values (?, ?, ?, ?, ?, ?)
            """,
            [
                (chunk_id, user["id"], record_id, chunk["speaker"], chunk["happened_at"], chunk["text"])
                for chunk_id, chunk in zip(chunk_ids, chunks)
            ],
        )
        connection.executemany(
            "insert into personal_vectors (chunk_id, user_id, dimension, vector) values (?, ?, ?, ?)",
            [
                (chunk_id, user["id"], len(vector) // 4, vector)
                for chunk_id, vector in zip(chunk_ids, vectors)
            ],
        )
        connection.execute(
            """
            insert into import_records
            (id, user_id, filename, source_type, rows, chunks, status, sha256, created_at)
            values (?, ?, ?, 'clipboard', ?, ?, 'done', ?, ?)
            """,
            (record_id, user["id"], title, len(result.rows), len(chunks), sha, stamp),
        )

    log(user["id"], "导入文本", f"{title} · {len(result.rows)} 条 · {len(chunks)} 个片段")
    return {
        "record_id": record_id,
        "filename": title,
        "source_type": "clipboard",
        "rows": len(result.rows),
        "chunks": len(chunks),
        "status": "done",
        "created_at": stamp,
        "duplicated": False,
    }


@router.get("/records")
def list_records(user: dict = Depends(current_user)):
    with connect() as connection:
        rows = connection.execute(
            """
            select * from import_records
            where user_id = ?
            order by created_at desc, rowid desc
            """,
            (user["id"],),
        ).fetchall()
    return [_record_payload(row) for row in rows]


@router.delete("/records/{record_id}")
def delete_record(record_id: str, user: dict = Depends(current_user)):
    with connect() as connection:
        row = connection.execute(
            "select * from import_records where id = ? and user_id = ?",
            (record_id, user["id"]),
        ).fetchone()
        if row is None:
            raise HTTPException(status_code=404, detail="导入记录不存在")
        connection.execute(
            "delete from personal_vectors where chunk_id in "
            "(select id from personal_chunks where record_id = ?)",
            (record_id,),
        )
        connection.execute(
            "delete from personal_chunks where record_id = ?", (record_id,)
        )
        connection.execute("delete from import_records where id = ?", (record_id,))
    log(user["id"], "删除导入", row["filename"])
    return {"ok": True}
