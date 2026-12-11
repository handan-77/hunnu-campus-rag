"""邮箱 SMTP 验证码通道（Python 标准库 smtplib，零第三方依赖）。

设计原则
--------
1. **配置驱动**：只有 SMTP_HOST / SMTP_USER / SMTP_PASSWORD 全部配齐才走真实下发；
   任一缺失自动退回演示模式，保证本地开发和无邮箱凭据环境可用。
2. **不落密钥**：授权码只读环境变量，绝不写日志、不返回给前端。
3. **自动识别服务商**：QQ/163/126/Gmail/Outlook 按邮箱域名自动推断 SMTP 主机、
   端口和加密方式；也允许全部手动覆盖（企业邮箱 / 自建邮件服务器）。
4. **失败不吞**：真实下发失败抛 RuntimeError，由路由层转成用户可读提示。

环境变量
--------
    SMTP_HOST           SMTP 服务器（留空则按发件邮箱域名自动推断）
    SMTP_PORT           SMTP 端口（留空则按服务商默认：465 或 587）
    SMTP_USER           发件邮箱账号（如 xxx@qq.com）
    SMTP_PASSWORD       邮箱授权码 / SMTP 密码（不是登录密码！）
    SMTP_FROM           发件人显示名（默认「校园智能助手」）
    SMTP_SECURITY       ssl / starttls / none（留空按端口自动判断）
    SMTP_TIMEOUT        连接超时秒数（默认 12）

常见邮箱授权码获取见项目根目录 EMAIL_SETUP.md。
"""

from __future__ import annotations

import os
import re
import smtplib
import ssl
from email.header import Header
from email.message import EmailMessage
from email.utils import formataddr
from typing import Any

_EMAIL_RE = re.compile(r"^[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}$")

# 域名后缀 -> (smtp host, port, security)
_PROVIDERS: dict[str, tuple[str, int, str]] = {
    "qq.com": ("smtp.qq.com", 465, "ssl"),
    "foxmail.com": ("smtp.qq.com", 465, "ssl"),
    "163.com": ("smtp.163.com", 465, "ssl"),
    "126.com": ("smtp.126.com", 465, "ssl"),
    "yeah.net": ("smtp.yeah.net", 465, "ssl"),
    "gmail.com": ("smtp.gmail.com", 587, "starttls"),
    "outlook.com": ("smtp-mail.outlook.com", 587, "starttls"),
    "hotmail.com": ("smtp-mail.outlook.com", 587, "starttls"),
    "live.com": ("smtp-mail.outlook.com", 587, "starttls"),
    "sina.com": ("smtp.sina.com", 465, "ssl"),
    "sina.cn": ("smtp.sina.cn", 465, "ssl"),
    "139.com": ("smtp.139.com", 465, "ssl"),
}


def normalize_email(email: str) -> str:
    """规范化邮箱：去空格、转小写；格式非法抛 ValueError。"""
    raw = (email or "").strip().lower()
    if not _EMAIL_RE.fullmatch(raw):
        raise ValueError("邮箱格式不正确，请填写有效的邮箱地址")
    return raw


def mail_config() -> dict[str, Any]:
    """读取并汇总邮箱配置；绝不返回密码明文。"""
    return {
        "host": os.getenv("SMTP_HOST", "").strip(),
        "port": os.getenv("SMTP_PORT", "").strip(),
        "user": os.getenv("SMTP_USER", "").strip(),
        "has_password": bool(os.getenv("SMTP_PASSWORD", "").strip()),
        "from_name": os.getenv("SMTP_FROM", "校园智能助手").strip() or "校园智能助手",
        "security": os.getenv("SMTP_SECURITY", "").strip().lower(),
        "timeout": os.getenv("SMTP_TIMEOUT", "12").strip(),
    }


def mail_enabled() -> bool:
    """配置是否齐备——主机、账号、授权码齐备才真实下发。"""
    cfg = mail_config()
    return bool(cfg["host"] and cfg["user"] and cfg["has_password"])


def _infer_provider(email: str) -> tuple[str, int, str]:
    """按发件邮箱域名推断 SMTP 参数；未知域名返回空主机，要求手动配置。"""
    domain = email.rsplit("@", 1)[-1].lower()
    for suffix, params in _PROVIDERS.items():
        if domain == suffix or domain.endswith("." + suffix):
            return params
    return ("", 0, "")


def _resolve_smtp_params(cfg: dict[str, Any]) -> tuple[str, int, str]:
    """合并手动配置与服务商推断，返回 (host, port, security)。"""
    user = cfg["user"]
    host, port, security = _infer_provider(user)

    if cfg["host"]:
        host = cfg["host"]
    if cfg["port"]:
        try:
            port = int(cfg["port"])
        except ValueError:
            port = 0
    if cfg["security"] in ("ssl", "starttls", "none"):
        security = cfg["security"]

    if not host:
        raise RuntimeError(
            "无法识别发件邮箱的 SMTP 服务器，请在 .env 中显式配置 SMTP_HOST / SMTP_PORT / SMTP_SECURITY"
        )
    if not port:
        port = 465 if security == "ssl" else 587
    if not security:
        security = "ssl" if port == 465 else "starttls"
    return host, port, security


def _build_message(sender: str, from_name: str, to: str, code: str, ttl_min: int) -> EmailMessage:
    """构造验证码邮件（纯文本 + HTML 双份）。"""
    subject = f"【校园智能助手】邮箱验证码 {code}"
    text = (
        f"您好，\n\n"
        f"您正在注册/登录校园智能助手，本次邮箱验证码为：{code}\n\n"
        f"验证码 {ttl_min} 分钟内有效，请勿转发给他人。\n"
        f"若非本人操作，请忽略此邮件。\n\n"
        f"—— 湖南师范大学 · 校园智能助手"
    )
    html = f"""<div style="font-family:-apple-system,Segoe UI,Arial,sans-serif;max-width:520px;margin:auto;color:#333">
      <h2 style="color:#a4232b">校园智能助手 · 邮箱验证码</h2>
      <p>您好，您正在注册/登录校园智能助手。</p>
      <div style="margin:22px 0;padding:16px 20px;background:#faf8f5;border:1px solid #e7e0d6;border-radius:10px">
        <div style="font-size:13px;color:#888">本次验证码</div>
        <div style="font-size:30px;font-weight:700;letter-spacing:6px;color:#a4232b;margin-top:6px">{code}</div>
      </div>
      <p style="font-size:13px;color:#666">验证码 {ttl_min} 分钟内有效，请勿转发给他人。若非本人操作，请忽略此邮件。</p>
      <p style="font-size:12px;color:#999;margin-top:24px">—— 湖南师范大学 · 校园智能助手</p>
    </div>"""

    msg = EmailMessage()
    msg["Subject"] = Header(subject, "utf-8")
    msg["From"] = formataddr((str(Header(from_name, "utf-8")), sender))
    msg["To"] = to
    msg.set_content(text)
    msg.add_alternative(html, subtype="html")
    return msg


def send_verification_code(
    to_email: str, code: str, ttl_min: int = 5, timeout: int | None = None
) -> dict[str, Any]:
    """发送邮箱验证码。

    Returns:
        {"ok": True, "demo": False, "email": "...", "provider": "smtp.qq.com"}
        演示模式下返回 {"ok": True, "demo": True, ...}，由路由层决定是否回显 dev_code。

    Raises:
        ValueError: 邮箱格式非法。
        RuntimeError: 配置不全或真实下发失败。
    """
    to = normalize_email(to_email)
    cfg = mail_config()
    if not mail_enabled():
        return {"ok": True, "demo": True, "email": to, "provider": ""}

    host, port, security = _resolve_smtp_params(cfg)
    password = os.getenv("SMTP_PASSWORD", "").strip()
    sender = cfg["user"]
    msg = _build_message(sender, cfg["from_name"], to, code, ttl_min)
    effective_timeout = int(timeout or cfg["timeout"] or 12)

    try:
        if security == "ssl":
            context = ssl.create_default_context()
            with smtplib.SMTP_SSL(host, port, timeout=effective_timeout, context=context) as server:
                server.login(sender, password)
                server.send_message(msg)
        elif security == "starttls":
            with smtplib.SMTP(host, port, timeout=effective_timeout) as server:
                server.starttls(context=ssl.create_default_context())
                server.login(sender, password)
                server.send_message(msg)
        else:
            with smtplib.SMTP(host, port, timeout=effective_timeout) as server:
                server.login(sender, password)
                server.send_message(msg)
    except smtplib.SMTPAuthenticationError as exc:
        raise RuntimeError(
            "邮箱登录失败：授权码不正确或未开启 SMTP 服务。QQ/163 需在邮箱设置里生成「授权码」，不能用登录密码。"
        ) from exc
    except smtplib.SMTPException as exc:
        raise RuntimeError(f"邮件发送失败（SMTP）：{exc}") from exc
    except (OSError, ssl.SSLError) as exc:
        raise RuntimeError(f"无法连接邮件服务器 {host}:{port}：{exc}") from exc

    return {"ok": True, "demo": False, "email": to, "provider": host}
