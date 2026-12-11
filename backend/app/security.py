"""密码哈希与登录态。

密码用 PBKDF2-SHA256 加随机盐存储，不存明文；登录成功后发放不透明 token，
token 落在 sessions 表里，可真正过期与注销。
"""

from __future__ import annotations

import hashlib
import hmac
import secrets
from datetime import datetime, timedelta

from fastapi import Header, HTTPException

from .db import CST, connect, now_text

ITERATIONS = 200_000
TOKEN_DAYS = 7


def hash_password(password: str, salt: str | None = None) -> str:
    salt = salt or secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac(
        "sha256", password.encode("utf-8"), salt.encode("utf-8"), ITERATIONS
    ).hex()
    return f"{salt}${digest}"


def verify_password(password: str, stored: str) -> bool:
    try:
        salt, digest = stored.split("$", 1)
    except ValueError:
        return False
    candidate = hashlib.pbkdf2_hmac(
        "sha256", password.encode("utf-8"), salt.encode("utf-8"), ITERATIONS
    ).hex()
    return hmac.compare_digest(candidate, digest)


def issue_token(user_id: str) -> str:
    token = secrets.token_urlsafe(32)
    now = datetime.now(CST)
    expires = now + timedelta(days=TOKEN_DAYS)
    with connect() as connection:
        connection.execute(
            "insert into sessions (token, user_id, created_at, expires_at) values (?, ?, ?, ?)",
            (token, user_id, now_text(now), now_text(expires)),
        )
    return token


def revoke_token(token: str) -> None:
    with connect() as connection:
        connection.execute("delete from sessions where token = ?", (token,))


def user_payload(row) -> dict:
    keys = row.keys()
    return {
        "id": row["id"],
        "username": row["username"],
        "name": row["name"],
        "college": row["college"] or "",
        "grade": row["grade"] or "",
        "student_id": row["student_id"] or "",
        "email": row["email"] or "",
        "phone": (row["phone"] or "") if "phone" in keys else "",
        "avatar_text": (row["name"] or row["username"] or "?")[:1],
        # 自定义头像（data URL 或外链）；为空时前端回退到 avatar_text 首字
        "avatar": (row["avatar"] or "") if "avatar" in keys else "",
        "created_at": row["created_at"],
    }


def _token_from_header(authorization: str | None) -> str:
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(status_code=401, detail="请先登录")
    return authorization.split(" ", 1)[1].strip()


def current_user(authorization: str | None = Header(default=None)) -> dict:
    token = _token_from_header(authorization)
    with connect() as connection:
        row = connection.execute(
            """
            select u.* from sessions s
            join users u on u.id = s.user_id
            where s.token = ? and s.expires_at > ?
            """,
            (token, now_text()),
        ).fetchone()
    if row is None:
        raise HTTPException(status_code=401, detail="登录已失效，请重新登录")
    return user_payload(row)


def current_token(authorization: str | None = Header(default=None)) -> str:
    return _token_from_header(authorization)
