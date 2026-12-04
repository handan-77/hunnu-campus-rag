"""认证路由：注册、登录、验证码登录、当前用户、登出。"""

from __future__ import annotations

import hmac
import os
import random
import time
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from .db import CST, connect, log, new_id, now_text
from .security import (
    current_token,
    current_user,
    hash_password,
    issue_token,
    revoke_token,
    user_payload,
    verify_password,
)

router = APIRouter(prefix="/api/auth", tags=["auth"])

# ---- 验证码登录 ----
# 未接短信服务商时走演示模式：验证码固定、直接回传给前端显示。
# 配置 SMS_PROVIDER 后应改为真实下发并禁止回显（此处保留扩展点）。
DEMO_CODE = os.getenv("LOGIN_DEMO_CODE", "123456")
DEMO_MODE = os.getenv("LOGIN_SMS_PROVIDER", "") == ""
CODE_TTL_SECONDS = 300


class RegisterIn(BaseModel):
    username: str = Field(min_length=3, max_length=32)
    password: str = Field(min_length=6, max_length=64)
    name: str = Field(min_length=1, max_length=32)
    college: str = ""
    grade: str = ""
    student_id: str = ""


class LoginIn(BaseModel):
    username: str
    password: str


class CodeRequestIn(BaseModel):
    account: str = Field(min_length=3, max_length=64, description="学号或校园邮箱")


class CodeLoginIn(BaseModel):
    account: str = Field(min_length=3, max_length=64)
    code: str = Field(min_length=4, max_length=8)


class ProfileIn(BaseModel):
    name: str | None = None
    college: str | None = None
    grade: str | None = None
    student_id: str | None = None
    email: str | None = None
    # 头像：前端会把图片压缩成小尺寸 data URL（base64），上限约 200KB
    avatar: str | None = Field(default=None, max_length=280_000)


@router.post("/register")
def register(body: RegisterIn):
    with connect() as connection:
        exists = connection.execute(
            "select 1 from users where username = ?", (body.username,)
        ).fetchone()
        if exists:
            raise HTTPException(status_code=400, detail="用户名已被占用")

        user_id = new_id("u")
        connection.execute(
            """
            insert into users
            (id, username, password_hash, name, college, grade, student_id, email, created_at)
            values (?, ?, ?, ?, ?, ?, ?, '', ?)
            """,
            (
                user_id,
                body.username,
                hash_password(body.password),
                body.name,
                body.college,
                body.grade,
                body.student_id,
                now_text(),
            ),
        )
        connection.execute("insert into preferences (user_id) values (?)", (user_id,))
        connection.execute(
            "insert into notifications (id, user_id, title, body, kind, read, created_at) values (?, ?, ?, ?, 'system', 0, ?)",
            (
                f"n_{user_id[-8:]}",
                user_id,
                "欢迎使用校园智能助手",
                "你的账号已创建。所有对话与导入数据仅本人可见，可在个人中心随时管理。",
                now_text(),
            ),
        )
        row = connection.execute("select * from users where id = ?", (user_id,)).fetchone()

    log(user_id, "注册", f"用户名 {body.username}")
    return {"token": issue_token(user_id), "user": user_payload(row)}


@router.post("/login")
def login(body: LoginIn):
    with connect() as connection:
        row = connection.execute(
            "select * from users where username = ?", (body.username,)
        ).fetchone()
    if row is None or not verify_password(body.password, row["password_hash"]):
        raise HTTPException(status_code=401, detail="用户名或密码不正确")
    log(row["id"], "登录", "")
    return {"token": issue_token(row["id"]), "user": user_payload(row)}


# ---------------------------------------------------------------- 验证码登录


def _code_row_id(account: str) -> str:
    return f"code_{account.strip().lower()}"


def _purge_expired_codes(connection) -> None:
    connection.execute(
        "delete from login_codes where expires_at < ?", (now_text(),)
    )


@router.post("/code/request")
def request_code(body: CodeRequestIn):
    """发送登录验证码。

    演示模式（未配置短信服务商）：验证码固定为 LOGIN_DEMO_CODE（默认 123456），
    并在响应里回显 dev_code 供前端提示，方便无短信通道时演示与联调。
    接真实短信后：把 dev_code 去掉，改为调用服务商 API 下发。
    """
    account = body.account.strip()
    code = DEMO_CODE if DEMO_MODE else f"{random.randint(0, 999999):06d}"
    expires = datetime.fromtimestamp(time.time() + CODE_TTL_SECONDS, CST)
    with connect() as connection:
        _purge_expired_codes(connection)
        connection.execute(
            """
            insert or replace into login_codes (id, account, code, attempts, expires_at, created_at)
            values (?, ?, ?, 0, ?, ?)
            """,
            (_code_row_id(account), account.lower(), code, now_text(expires), now_text()),
        )
        exists = connection.execute(
            "select 1 from users where username = ? or student_id = ?",
            (account, account),
        ).fetchone()
    payload = {
        "ok": True,
        "demo": DEMO_MODE,
        "expires_in": CODE_TTL_SECONDS,
        # 账号是否已注册：未注册时前端提示「将自动创建账号」
        "registered": bool(exists),
    }
    if DEMO_MODE:
        payload["dev_code"] = code
    return payload


@router.post("/code/login")
def login_with_code(body: CodeLoginIn):
    """校验验证码并登录；账号不存在时自动创建（学号即账号）。"""
    account = body.account.strip()
    with connect() as connection:
        _purge_expired_codes(connection)
        code_row = connection.execute(
            "select * from login_codes where id = ?", (_code_row_id(account),)
        ).fetchone()
        if code_row is None:
            raise HTTPException(status_code=400, detail="验证码不存在或已过期，请重新获取")
        if int(code_row["attempts"]) >= 5:
            connection.execute("delete from login_codes where id = ?", (_code_row_id(account),))
            raise HTTPException(status_code=429, detail="尝试次数过多，请重新获取验证码")
        if not hmac.compare_digest(str(code_row["code"]), body.code.strip()):
            connection.execute(
                "update login_codes set attempts = attempts + 1 where id = ?",
                (_code_row_id(account),),
            )
            raise HTTPException(status_code=400, detail="验证码不正确")

        connection.execute("delete from login_codes where id = ?", (_code_row_id(account),))
        row = connection.execute(
            "select * from users where username = ? or student_id = ?", (account, account)
        ).fetchone()

    created = False
    if row is None:
        user_id = new_id("u")
        # 学号本身作为用户名与学号；随机口令占位（该账号只能验证码登录）
        with connect() as connection:
            connection.execute(
                """
                insert into users (id, username, password_hash, name, college, grade, student_id, email, created_at)
                values (?, ?, ?, ?, '', '', ?, '', ?)
                """,
                (
                    user_id,
                    account,
                    hash_password(new_id("pwd")),
                    "同学" + account[-4:],
                    account,
                    now_text(),
                ),
            )
            connection.execute("insert into preferences (user_id) values (?)", (user_id,))
            connection.execute(
                "insert into notifications (id, user_id, title, body, kind, read, created_at) values (?, ?, ?, ?, 'system', 0, ?)",
                (
                    f"n_{user_id[-8:]}",
                    user_id,
                    "欢迎使用校园智能助手",
                    "你的账号已通过验证码登录创建。所有对话与导入数据仅本人可见。",
                    now_text(),
                ),
            )
            row = connection.execute("select * from users where id = ?", (user_id,)).fetchone()
        created = True

    log(row["id"], "验证码登录", "新账号" if created else "")
    return {"token": issue_token(row["id"]), "user": user_payload(row), "created": created}


@router.get("/me")
def me(user: dict = Depends(current_user)):
    return {"user": user}


@router.patch("/me")
def update_me(body: ProfileIn, user: dict = Depends(current_user)):
    fields = {key: value for key, value in body.model_dump().items() if value is not None}
    avatar = fields.get("avatar")
    if avatar:
        if not (avatar.startswith("data:image/") or avatar.startswith("http://") or avatar.startswith("https://")):
            raise HTTPException(status_code=400, detail="头像格式无效，请上传图片")
    if fields:
        assignments = ", ".join(f"{key} = ?" for key in fields)
        with connect() as connection:
            connection.execute(
                f"update users set {assignments} where id = ?",
                (*fields.values(), user["id"]),
            )
            row = connection.execute(
                "select * from users where id = ?", (user["id"],)
            ).fetchone()
        log(user["id"], "修改资料", "、".join(fields))
        return {"user": user_payload(row)}
    return {"user": user}


@router.post("/logout")
def logout(token: str = Depends(current_token)):
    revoke_token(token)
    return {"ok": True}
