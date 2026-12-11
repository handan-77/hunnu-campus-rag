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
from .sms import normalize_phone, send_verification_code, sms_enabled
from .mail import normalize_email, send_verification_code as send_email_code, mail_enabled

router = APIRouter(prefix="/api/auth", tags=["auth"])

# ---- 验证码登录 ----
# 未接短信服务商时走演示模式：验证码固定、直接回传给前端显示。
# 配置 SMS_PROVIDER 后应改为真实下发并禁止回显（此处保留扩展点）。
DEMO_CODE = os.getenv("LOGIN_DEMO_CODE", "123456")
DEMO_MODE = os.getenv("LOGIN_SMS_PROVIDER", "") == ""
CODE_TTL_SECONDS = 300
# 短信防刷：同一手机号 60 秒内只能发一次，每天最多 10 次
SMS_RESEND_SECONDS = 60
SMS_DAILY_LIMIT = 10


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


class SmsSendIn(BaseModel):
    phone: str = Field(min_length=11, max_length=20, description="中国大陆手机号")
    purpose: str = Field(default="register", pattern="^(register|login)$")


class SmsRegisterIn(BaseModel):
    phone: str = Field(min_length=11, max_length=20)
    code: str = Field(min_length=4, max_length=8)
    password: str = Field(min_length=6, max_length=64)
    name: str = Field(min_length=1, max_length=32)
    college: str = Field(min_length=1, max_length=64)
    grade: str = Field(min_length=1, max_length=32)
    student_id: str = Field(min_length=1, max_length=64)


class SmsLoginIn(BaseModel):
    phone: str = Field(min_length=11, max_length=20)
    password: str = Field(min_length=1, max_length=64)


class EmailSendIn(BaseModel):
    email: str = Field(max_length=120, description="邮箱地址")
    purpose: str = Field(default="register", pattern="^(register|login)$")


class EmailRegisterIn(BaseModel):
    email: str = Field(max_length=120)
    code: str = Field(min_length=4, max_length=8)
    password: str = Field(min_length=6, max_length=64)
    name: str = Field(min_length=1, max_length=32)
    college: str = Field(min_length=1, max_length=64)
    grade: str = Field(min_length=1, max_length=32)
    student_id: str = Field(min_length=1, max_length=64)


class EmailLoginIn(BaseModel):
    email: str = Field(max_length=120)
    password: str = Field(min_length=1, max_length=64)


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


# ---------------------------------------------------------------- 手机号 + 腾讯云短信


def _sms_code_id(phone: str, purpose: str) -> str:
    return f"sms_{purpose}_{phone.lstrip('+').lstrip('86')}"


def _check_sms_rate_limit(connection, phone: str, purpose: str) -> None:
    """发送限流：60 秒间隔 + 每日 10 次（按手机号+用途计）。"""
    row = connection.execute(
        "select created_at from login_codes where id = ?",
        (_sms_code_id(phone, purpose),),
    ).fetchone()
    if row and row["created_at"]:
        try:
            last = datetime.strptime(row["created_at"], "%Y-%m-%d %H:%M").replace(tzinfo=CST)
            elapsed = (datetime.now(CST) - last).total_seconds()
            if elapsed < SMS_RESEND_SECONDS:
                raise HTTPException(
                    status_code=429,
                    detail=f"发送太频繁，请 {SMS_RESEND_SECONDS - int(elapsed)} 秒后重试",
                )
        except ValueError:
            pass
    today = now_text()[:10]
    # 只统计「该手机号 + 该用途」当天发送次数；login_codes 是按 id 覆盖的，
    # 所以这里统计的是当日累计发送过的不同验证码条目（重发会覆盖，计数仍递增有界）。
    count = connection.execute(
        "select count(*) from sms_send_log where phone = ? and purpose = ? and day = ?",
        (phone, purpose, today),
    ).fetchone()[0]
    if count >= SMS_DAILY_LIMIT:
        raise HTTPException(status_code=429, detail="今日发送次数已达上限，请明天再试")


@router.post("/sms/send")
def sms_send(body: SmsSendIn):
    """发送手机号验证码。

    未配置腾讯云密钥时走演示模式：验证码固定为 DEMO_CODE 并回显 dev_code；
    配置后真实下发，响应里不回显验证码（防泄露）。
    """
    try:
        phone = normalize_phone(body.phone)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    code = DEMO_CODE if not sms_enabled() else f"{random.randint(0, 999999):06d}"

    with connect() as connection:
        _check_sms_rate_limit(connection, phone, body.purpose)
        expires = datetime.fromtimestamp(time.time() + CODE_TTL_SECONDS, CST)
        connection.execute(
            """
            insert or replace into login_codes
            (id, account, code, attempts, expires_at, created_at, purpose, sent_at)
            values (?, ?, ?, 0, ?, ?, ?, ?)
            """,
            (
                _sms_code_id(phone, body.purpose),
                phone,
                code,
                now_text(expires),
                now_text(),
                body.purpose,
                now_text(),
            ),
        )
        registered = connection.execute(
            "select 1 from users where phone = ?", (phone,)
        ).fetchone()

    if sms_enabled():
        try:
            result = send_verification_code(phone, code)
        except RuntimeError as exc:
            raise HTTPException(status_code=502, detail=str(exc))
    else:
        result = {"demo": True, "request_id": ""}

    # 发送成功后记一笔，用于每日次数限流（演示模式同样计数，便于测试防刷）
    with connect() as connection:
        connection.execute(
            "insert into sms_send_log (phone, purpose, day, created_at) values (?, ?, ?, ?)",
            (phone, body.purpose, now_text()[:10], now_text()),
        )

    payload = {
        "ok": True,
        "demo": bool(result.get("demo")),
        "expires_in": CODE_TTL_SECONDS,
        "registered": bool(registered),
    }
    if result.get("demo"):
        payload["dev_code"] = code
    return payload


@router.post("/sms/register")
def sms_register(body: SmsRegisterIn):
    """校验短信验证码并创建账号；手机号即登录账号。"""
    try:
        phone = normalize_phone(body.phone)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    code_id = _sms_code_id(phone, "register")

    with connect() as connection:
        _purge_expired_codes(connection)
        row = connection.execute(
            "select * from login_codes where id = ? and purpose = 'register'", (code_id,)
        ).fetchone()
        if row is None:
            raise HTTPException(status_code=400, detail="验证码不存在或已过期，请重新获取")
        if int(row["attempts"]) >= 5:
            connection.execute("delete from login_codes where id = ?", (code_id,))
            raise HTTPException(status_code=429, detail="尝试次数过多，请重新获取验证码")
        if not hmac.compare_digest(str(row["code"]), body.code.strip()):
            connection.execute(
                "update login_codes set attempts = attempts + 1 where id = ?", (code_id,)
            )
            raise HTTPException(status_code=400, detail="验证码不正确")
        if connection.execute("select 1 from users where phone = ?", (phone,)).fetchone():
            raise HTTPException(status_code=400, detail="该手机号已注册，请直接登录")
        if connection.execute(
            "select 1 from users where username = ?", (phone,)
        ).fetchone():
            raise HTTPException(status_code=400, detail="该手机号已注册，请直接登录")

        # 验证码正确，消费掉
        connection.execute("delete from login_codes where id = ?", (code_id,))
        user_id = new_id("u")
        connection.execute(
            """
            insert into users
            (id, username, password_hash, name, college, grade, student_id, email, phone, created_at)
            values (?, ?, ?, ?, ?, ?, ?, '', ?, ?)
            """,
            (
                user_id,
                phone,
                hash_password(body.password),
                body.name,
                body.college,
                body.grade,
                body.student_id,
                phone,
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
        user_row = connection.execute("select * from users where id = ?", (user_id,)).fetchone()

    log(user_id, "手机号注册", phone[-4:])
    return {"token": issue_token(user_id), "user": user_payload(user_row)}


@router.post("/sms/login")
def sms_login(body: SmsLoginIn):
    """手机号 + 密码登录（注册时设置的密码）。"""
    try:
        phone = normalize_phone(body.phone)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    with connect() as connection:
        row = connection.execute(
            "select * from users where phone = ?", (phone,)
        ).fetchone()
    if row is None:
        raise HTTPException(status_code=401, detail="该手机号尚未注册")
    if not verify_password(body.password, row["password_hash"]):
        raise HTTPException(status_code=401, detail="密码不正确")
    log(row["id"], "手机号登录", phone[-4:])
    return {"token": issue_token(row["id"]), "user": user_payload(row)}


# ---------------------------------------------------------------- 邮箱 + SMTP 验证码


def _email_code_id(email: str, purpose: str) -> str:
    return f"email_{purpose}_{email}"


def _check_email_rate_limit(connection, email: str, purpose: str) -> None:
    """发送限流：60 秒间隔 + 每日 10 次（按邮箱+用途计）。

    重发间隔基于 email_send_log（永不删除），而非 login_codes（注册/验码成功后会删除），
    避免验证码被消费后限流失效。
    """
    today = now_text()[:10]
    # 当日累计发送次数
    count = connection.execute(
        "select count(*) from email_send_log where email = ? and purpose = ? and day = ?",
        (email, purpose, today),
    ).fetchone()[0]
    if count >= SMS_DAILY_LIMIT:
        raise HTTPException(status_code=429, detail="今日发送次数已达上限，请明天再试")
    # 最近一次发送时间 → 60 秒间隔
    last_row = connection.execute(
        """
        select created_at from email_send_log
        where email = ? and purpose = ?
        order by id desc limit 1
        """,
        (email, purpose),
    ).fetchone()
    if last_row and last_row["created_at"]:
        try:
            last = datetime.strptime(last_row["created_at"], "%Y-%m-%d %H:%M").replace(tzinfo=CST)
            elapsed = (datetime.now(CST) - last).total_seconds()
            if elapsed < SMS_RESEND_SECONDS:
                raise HTTPException(
                    status_code=429,
                    detail=f"发送太频繁，请 {SMS_RESEND_SECONDS - int(elapsed)} 秒后重试",
                )
        except ValueError:
            pass


@router.post("/email/send")
def email_send(body: EmailSendIn):
    """发送邮箱验证码。

    未配置 SMTP 时走演示模式：验证码固定为 DEMO_CODE 并回显 dev_code；
    配置后真实下发邮件，响应里不回显验证码（防泄露）。
    """
    try:
        email = normalize_email(body.email)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    real = mail_enabled()
    code = DEMO_CODE if not real else f"{random.randint(0, 999999):06d}"

    with connect() as connection:
        _check_email_rate_limit(connection, email, body.purpose)
        expires = datetime.fromtimestamp(time.time() + CODE_TTL_SECONDS, CST)
        connection.execute(
            """
            insert or replace into login_codes
            (id, account, code, attempts, expires_at, created_at, purpose, sent_at)
            values (?, ?, ?, 0, ?, ?, ?, ?)
            """,
            (
                _email_code_id(email, body.purpose),
                email,
                code,
                now_text(expires),
                now_text(),
                body.purpose,
                now_text(),
            ),
        )
        registered = connection.execute(
            "select 1 from users where email = ? or username = ?", (email, email)
        ).fetchone()

    if real:
        try:
            result = send_email_code(email, code, ttl_min=CODE_TTL_SECONDS // 60)
        except RuntimeError as exc:
            raise HTTPException(status_code=502, detail=str(exc))
    else:
        result = {"demo": True}

    # 发送成功后记一笔，用于每日次数限流（演示模式同样计数）
    with connect() as connection:
        connection.execute(
            "insert into email_send_log (email, purpose, day, created_at) values (?, ?, ?, ?)",
            (email, body.purpose, now_text()[:10], now_text()),
        )

    payload = {
        "ok": True,
        "demo": bool(result.get("demo")),
        "expires_in": CODE_TTL_SECONDS,
        "registered": bool(registered),
    }
    if result.get("demo"):
        payload["dev_code"] = code
    return payload


@router.post("/email/register")
def email_register(body: EmailRegisterIn):
    """校验邮箱验证码并创建账号；邮箱即登录账号。"""
    try:
        email = normalize_email(body.email)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    code_id = _email_code_id(email, "register")

    with connect() as connection:
        _purge_expired_codes(connection)
        row = connection.execute(
            "select * from login_codes where id = ? and purpose = 'register'", (code_id,)
        ).fetchone()
        if row is None:
            raise HTTPException(status_code=400, detail="验证码不存在或已过期，请重新获取")
        if int(row["attempts"]) >= 5:
            connection.execute("delete from login_codes where id = ?", (code_id,))
            raise HTTPException(status_code=429, detail="尝试次数过多，请重新获取验证码")
        if not hmac.compare_digest(str(row["code"]), body.code.strip()):
            connection.execute(
                "update login_codes set attempts = attempts + 1 where id = ?", (code_id,)
            )
            raise HTTPException(status_code=400, detail="验证码不正确")
        if connection.execute(
            "select 1 from users where email = ? or username = ?", (email, email)
        ).fetchone():
            raise HTTPException(status_code=400, detail="该邮箱已注册，请直接登录")

        # 验证码正确，消费掉
        connection.execute("delete from login_codes where id = ?", (code_id,))
        user_id = new_id("u")
        try:
            connection.execute(
                """
                insert into users
                (id, username, password_hash, name, college, grade, student_id, email, created_at)
                values (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    user_id,
                    email,
                    hash_password(body.password),
                    body.name,
                    body.college,
                    body.grade,
                    body.student_id,
                    email,
                    now_text(),
                ),
            )
        except Exception:
            raise HTTPException(status_code=400, detail="该邮箱已注册，请直接登录")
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
        user_row = connection.execute("select * from users where id = ?", (user_id,)).fetchone()

    log(user_id, "邮箱注册", email[:3] + "***")
    return {"token": issue_token(user_id), "user": user_payload(user_row)}


@router.post("/email/login")
def email_login(body: EmailLoginIn):
    """邮箱 + 密码登录（注册时设置的密码）。"""
    try:
        email = normalize_email(body.email)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    with connect() as connection:
        row = connection.execute(
            "select * from users where email = ? or username = ?", (email, email)
        ).fetchone()
    if row is None:
        raise HTTPException(status_code=401, detail="该邮箱尚未注册")
    if not verify_password(body.password, row["password_hash"]):
        raise HTTPException(status_code=401, detail="密码不正确")
    log(row["id"], "邮箱登录", email[:3] + "***")
    return {"token": issue_token(row["id"]), "user": user_payload(row)}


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
