"""个人知识库向量化与召回。

导入时用 campus_rag 同一个嵌入模型把切片编码存进 ``personal_vectors``，
提问时按余弦相似度召回。个人库与校园 Chroma 集合物理隔离，互不写入。
"""

from __future__ import annotations

import array
from pathlib import Path

from . import engine
from .db import connect

MIN_SCORE = 0.34
TOP_K = 3


def embed_texts(texts: list[str]) -> list[list[float]]:
    """复用主链路的嵌入模型，保证个人库与校园库同一向量空间。"""
    engine.ensure_ready()
    import retriever

    model = retriever.get_embedding_model()
    vectors = model.encode(texts, normalize_embeddings=True)
    return [[float(value) for value in vector] for vector in vectors]


def pack(vector: list[float]) -> bytes:
    return array.array("f", vector).tobytes()


def unpack(blob: bytes) -> array.array:
    values = array.array("f")
    values.frombytes(blob)
    return values


def build_vectors(chunks: list[dict]) -> list[bytes]:
    vectors = embed_texts([chunk["text"] for chunk in chunks])
    return [pack(vector) for vector in vectors]


def search(
    user_id: str,
    question: str,
    top_k: int = TOP_K,
    min_score: float = MIN_SCORE,
) -> list[dict]:
    """返回与校园来源同构的候选，供 agent_graph 合并引用。"""
    with connect() as connection:
        rows = connection.execute(
            """
            select c.id, c.text, c.speaker, c.happened_at, v.vector,
                   coalesce(r.filename, '') as filename
            from personal_chunks c
            join personal_vectors v on v.chunk_id = c.id
            left join import_records r on r.id = c.record_id
            where c.user_id = ?
            """,
            (user_id,),
        ).fetchall()
    if not rows:
        return []

    query_vector = embed_texts([question])[0]
    scored: list[tuple[float, object]] = []
    for row in rows:
        values = unpack(row["vector"])
        if len(values) != len(query_vector):
            continue
        score = sum(left * right for left, right in zip(values, query_vector))
        if score < min_score:
            continue
        scored.append((score, row))
    scored.sort(key=lambda item: item[0], reverse=True)

    results = []
    for score, row in scored[:top_k]:
        name = Path(row["filename"]).stem or "个人聊天记录"
        results.append(
            {
                "title": name,
                "content": row["text"],
                "score": round(float(score), 4),
                "source_url": "",
                "category": "个人库",
                "date": row["happened_at"] or "",
                "source_type": "personal",
                "content_status": "full_text",
            }
        )
    return results


def count_chunks(user_id: str) -> int:
    with connect() as connection:
        row = connection.execute(
            "select count(*) as n from personal_chunks where user_id = ?", (user_id,)
        ).fetchone()
    return int(row["n"])


def clear(user_id: str) -> None:
    with connect() as connection:
        connection.execute(
            "delete from personal_vectors where user_id = ?", (user_id,)
        )
        connection.execute(
            "delete from personal_chunks where user_id = ?", (user_id,)
        )
        connection.execute(
            "delete from import_records where user_id = ?", (user_id,)
        )
