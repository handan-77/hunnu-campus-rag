"""检索质量在线反馈闭环（P1-7）。

用户点「没用」时，把这条回答连同它当时的提问、命中来源与检索元数据
追加写入 ``_logs/badcase.jsonl``，一行一案例，供后续离线分析：
哪些问题经常被点「没用」、命中的来源质量如何、阈值是否合理。

点「有用」/取消不落 badcase（正样本已在 messages.feedback 里，可随时 join）。
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

from .config import get_settings
from .db import connect, log

settings = get_settings()


def _badcase_path() -> Path:
    log_dir = Path(settings.log_dir)
    if not log_dir.is_absolute():
        log_dir = Path(__file__).resolve().parent.parent / settings.log_dir
    return log_dir / "badcase.jsonl"


def record_feedback(message_id: int, conversation_id: str, user_id: str, value: str) -> None:
    """feedback 变更后的钩子；只对「没用」做案例沉淀，任何异常不影响主流程。"""
    if value != "down":
        return
    try:
        with connect() as connection:
            row = connection.execute(
                "select * from messages where id = ?", (message_id,)
            ).fetchone()
            if row is None:
                return
            question_row = connection.execute(
                "select text from messages where conversation_id = ? and role = 'user' "
                "and id < ? order by id desc limit 1",
                (conversation_id, message_id),
            ).fetchone()
        entry = {
            "ts": datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds"),
            "message_id": message_id,
            "conversation_id": conversation_id,
            "user_id": user_id,
            "question": (question_row["text"] if question_row else "")[:200],
            "answer": (row["text"] or "")[:500],
            "meta": row["meta"] or "",
            "retrieval_meta": row["retrieval_meta"] or "",
            "source_titles": [
                s.get("title", "")
                for s in json.loads(row["sources"] or "[]")
            ][:8],
            "cites": json.loads(row["cites"] or "[]"),
            "thinking_steps_count": len(json.loads(row["thinking_steps"] or "[]")),
        }
        path = _badcase_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(entry, ensure_ascii=False) + "\n")
        log(user_id, "反馈-没用", f"{conversation_id} · msg {message_id} 已沉淀为 badcase")
    except Exception:  # noqa: BLE001 — 反馈闭环失败不影响用户操作
        pass


def badcase_stats() -> dict:
    """简单聚合：badcase 总数、Top 提问（去重后按频次）。供管理端/复盘用。"""
    path = _badcase_path()
    if not path.exists():
        return {"total": 0, "top_questions": []}
    counter: dict[str, int] = {}
    total = 0
    with path.open("r", encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if not line:
                continue
            try:
                entry = json.loads(line)
            except json.JSONDecodeError:
                continue
            total += 1
            q = (entry.get("question") or "").strip()
            if q:
                counter[q] = counter.get(q, 0) + 1
    top = sorted(counter.items(), key=lambda kv: kv[1], reverse=True)[:10]
    return {"total": total, "top_questions": [{"question": q, "count": c} for q, c in top]}
