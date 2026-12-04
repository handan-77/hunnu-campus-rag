"""知识库页接口。

统计口径直接复用 ``campus_rag/scripts/kb_stats.py``（只读 SQLite），
保证网页上的数字和评测报告里的数字来自同一段代码。
"""

from __future__ import annotations

import importlib.util
import re
import sys
from functools import lru_cache

from fastapi import APIRouter, Depends, Query

from . import engine
from .security import current_user

router = APIRouter(prefix="/api/kb", tags=["kb"])

DATE_IN_TITLE = re.compile(r"20\d{2}[-年]\d{1,2}[-月]\d{1,2}")


@lru_cache(maxsize=1)
def _stats_module():
    engine.ensure_ready()
    path = engine.CAMPUS_ROOT / "scripts" / "kb_stats.py"
    spec = importlib.util.spec_from_file_location("campus_kb_stats", path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def _load_records() -> tuple[str, list[dict]]:
    module = _stats_module()
    profile = module.get_retrieval_profile(None)
    with module._connect(module.DB_PATH) as connection:
        _, segment_id = module.resolve_collection(
            connection, profile.collection_name
        )
        records = module.load_records(connection, segment_id)
    return profile.collection_name, records


def _group_sources(records: list[dict]) -> list[dict]:
    grouped: dict[str, dict] = {}
    for record in records:
        key = record["source_key"]
        entry = grouped.get(key)
        if entry is None:
            entry = {
                "title": record["title"] or "未命名资料",
                "category": record["category"],
                "chunks": 0,
                "full_chunks": 0,
                "source_url": record["source_url"],
            }
            grouped[key] = entry
        entry["chunks"] += 1
        if not record["is_stub"]:
            entry["full_chunks"] += 1
        if not entry["source_url"] and record["source_url"]:
            entry["source_url"] = record["source_url"]
    return list(grouped.values())


@router.get("/stats")
def stats(user: dict = Depends(current_user)):
    module = _stats_module()
    collection, records = _load_records()
    report = module.summarize(records, collection)
    return {
        "collection": report["collection"],
        "chunk_total": report["chunk_total"],
        "chunk_full_text": report["chunk_full_text"],
        "chunk_metadata_only": report["chunk_metadata_only"],
        "source_total": report["source_total"],
        "source_with_body": report["source_with_body"],
        "chunk_length": report["chunk_length"],
        "categories": report["categories"],
    }


@router.get("/sources")
def sources(
    category: str = Query(default=""),
    q: str = Query(default=""),
    page: int = Query(default=1, ge=1),
    size: int = Query(default=20, ge=1, le=100),
    user: dict = Depends(current_user),
):
    _, records = _load_records()
    keyword = q.strip().lower()
    items = []
    for entry in _group_sources(records):
        if category and entry["category"] != category:
            continue
        if keyword and keyword not in entry["title"].lower():
            continue
        match = DATE_IN_TITLE.search(entry["title"])
        items.append(
            {
                "title": entry["title"],
                "category": entry["category"],
                "chunks": entry["chunks"],
                "content_status": (
                    "full_text" if entry["full_chunks"] else "metadata_only"
                ),
                "updated_at": match.group(0) if match else "",
                "source_url": entry["source_url"],
            }
        )
    items.sort(key=lambda item: (-item["chunks"], item["title"]))
    total = len(items)
    start = (page - 1) * size
    return {
        "total": total,
        "page": page,
        "size": size,
        "items": items[start : start + size],
    }
