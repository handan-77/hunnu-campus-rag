"""SQLite 持久化层：用户、会话、消息、导入记录、偏好、日志。

数据库文件固定放在 ``backend/data/app.db``，与 campus_rag 的 Chroma 库完全分开，
互不影响。
"""

from __future__ import annotations

import sqlite3
import uuid
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path

DATA_DIR = Path(__file__).resolve().parents[1] / "data"
DB_PATH = DATA_DIR / "app.db"
CST = timezone(timedelta(hours=8))

SCHEMA = """
create table if not exists users (
    id text primary key,
    username text unique not null,
    password_hash text not null,
    name text not null,
    college text default '',
    grade text default '',
    student_id text default '',
    email text default '',
    created_at text not null
);

create table if not exists sessions (
    token text primary key,
    user_id text not null,
    created_at text not null,
    expires_at text not null
);

create table if not exists conversations (
    id text primary key,
    user_id text not null,
    title text not null,
    created_at text not null,
    updated_at text not null
);

create table if not exists messages (
    id integer primary key autoincrement,
    conversation_id text not null,
    role text not null,
    text text not null,
    cites text default '[]',
    sources text default '[]',
    meta text default '',
    created_at text not null
);

create table if not exists import_records (
    id text primary key,
    user_id text not null,
    filename text not null,
    source_type text not null,
    rows integer default 0,
    chunks integer default 0,
    status text default 'done',
    sha256 text default '',
    created_at text not null
);

create table if not exists personal_chunks (
    id text primary key,
    user_id text not null,
    record_id text not null,
    speaker text default '',
    happened_at text default '',
    text text not null
);

create table if not exists personal_vectors (
    chunk_id text primary key,
    user_id text not null,
    dimension integer not null,
    vector blob not null
);

create table if not exists preferences (
    user_id text primary key,
    deep_think_default integer default 1,
    require_citation integer default 1,
    refuse_without_source integer default 1,
    isolate_personal_kb integer default 1
);

create table if not exists logs (
    id integer primary key autoincrement,
    user_id text not null,
    at text not null,
    action text not null,
    detail text default ''
);

create table if not exists notifications (
    id text primary key,
    user_id text not null,
    title text not null,
    body text default '',
    kind text default 'system',
    read integer default 0,
    created_at text not null
);

create table if not exists tickets (
    id text primary key,
    user_id text not null,
    service_slug text default '',
    name text not null,
    type text default '',
    detail text default '',
    status text default '待处理',
    created_at text not null,
    updated_at text not null
);

create table if not exists oauth_config (
    provider text primary key,
    enabled integer default 0,
    client_id text default '',
    note text default ''
);

create table if not exists login_codes (
    id text primary key,
    account text not null,
    code text not null,
    attempts integer default 0,
    expires_at text not null,
    created_at text not null,
    purpose text default 'login',
    sent_at text default ''
);

create table if not exists sms_send_log (
    id integer primary key autoincrement,
    phone text not null,
    purpose text not null,
    day text not null,
    created_at text not null
);
create index if not exists idx_sms_send_log on sms_send_log(phone, purpose, day);

create table if not exists email_send_log (
    id integer primary key autoincrement,
    email text not null,
    purpose text not null,
    day text not null,
    created_at text not null
);
create index if not exists idx_email_send_log on email_send_log(email, purpose, day);

create index if not exists idx_messages_conversation on messages(conversation_id);
create index if not exists idx_conversations_user on conversations(user_id);
create index if not exists idx_personal_chunks_user on personal_chunks(user_id);
create index if not exists idx_personal_vectors_user on personal_vectors(user_id);
"""


def now_text(moment: datetime | None = None) -> str:
    return (moment or datetime.now(CST)).strftime("%Y-%m-%d %H:%M")


def new_id(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex[:12]}"


@contextmanager
def connect():
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    # timeout + busy_timeout：并发写时等待锁而不是立刻抛 "database is locked"。
    # 30s 足够覆盖一次注册/工单这类多 INSERT 事务。
    connection = sqlite3.connect(DB_PATH, timeout=30)
    connection.row_factory = sqlite3.Row
    connection.execute("pragma foreign_keys = on")
    connection.execute("pragma busy_timeout = 30000")
    try:
        yield connection
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


def init_db() -> None:
    # WAL 让读写互不阻塞；journal_mode 必须在事务外、单连接设置。
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    bootstrap = sqlite3.connect(DB_PATH, timeout=30)
    try:
        bootstrap.execute("pragma journal_mode = wal")
        bootstrap.execute("pragma busy_timeout = 30000")
    finally:
        bootstrap.close()
    with connect() as connection:
        connection.executescript(SCHEMA)
        # 轻量迁移：老库补列（重复执行安全）
        for table, column, decl in [
            ("conversations", "pinned", "integer default 0"),
            ("conversations", "archived", "integer default 0"),
            ("messages", "retrieval_meta", "text default ''"),
            ("messages", "thinking_steps", "text default ''"),
            ("messages", "feedback", "text default ''"),
            ("users", "avatar", "text default ''"),
            ("oauth_config", "client_secret", "text default ''"),
            # 手机号注册：users 加 phone（默认空，老用户不受影响）
            ("users", "phone", "text default ''"),
            # 验证码表区分用途（注册/登录）+ 上次发送时间（防刷）
            ("login_codes", "purpose", "text default 'login'"),
            ("login_codes", "sent_at", "text default ''"),
        ]:
            cols = [r[1] for r in connection.execute(f"pragma table_info({table})")]
            if column not in cols:
                connection.execute(f"alter table {table} add column {column} {decl}")
        # 手机号唯一索引：SQLite 的 NULL/空串不参与唯一约束逐一排查——
        # 只对非空手机号建唯一索引，避免老用户空值冲突。
        connection.execute(
            "create unique index if not exists idx_users_phone on users(phone) where phone <> ''"
        )
        # 邮箱唯一索引（非空）：邮箱注册账号以邮箱为登录名。
        # 历史库可能已有重复/占位邮箱，建索引失败时降级为路由层校验，避免启动崩溃。
        try:
            connection.execute(
                "create unique index if not exists idx_users_email on users(email) where email <> ''"
            )
        except sqlite3.IntegrityError:
            pass
        # OAuth 开关种子：默认全部关闭，不伪造平台能力
        for provider, note in [
            ("wechat", "需要微信公众号/开放平台 appid+secret 并配置回调域名后方可启用"),
            ("qq", "需要 QQ 互联 appid+secret 并通过审核后方可启用"),
        ]:
            connection.execute(
                "insert or ignore into oauth_config (provider, enabled, client_id, note) values (?, 0, '', ?)",
                (provider, note),
            )


def log(user_id: str, action: str, detail: str = "") -> None:
    with connect() as connection:
        connection.execute(
            "insert into logs (user_id, at, action, detail) values (?, ?, ?, ?)",
            (user_id, now_text(), action, detail),
        )


def conversation_group(updated_at: str) -> str:
    """按更新时间把会话归到「今天 / 昨天 / 更早」，供侧栏分组使用。"""
    try:
        stamp = datetime.strptime(updated_at, "%Y-%m-%d %H:%M").replace(tzinfo=CST)
    except ValueError:
        return "更早"
    delta = (datetime.now(CST).date() - stamp.date()).days
    if delta <= 0:
        return "今天"
    if delta == 1:
        return "昨天"
    return "更早"
