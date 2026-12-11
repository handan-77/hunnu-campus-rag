"""腾讯云短信通道（TC3-HMAC-SHA256 原生签名，零第三方依赖）。

设计原则
--------
1. **配置驱动**：只有 SecretId / SecretKey / SignName / TemplateID 全部配齐才走真实下发；
   任何一项缺失自动退回演示模式（不报错、不回显验证码之外的内容），保证本地开发和无密钥环境可用。
2. **不落密钥**：密钥只读环境变量，绝不写日志、不返回给前端。
3. **失败不吞**：真实下发失败时抛出明确异常，由路由层转成用户可读提示，避免"发了但用户没收到"。

环境变量
--------
    TENCENTCLOUD_SECRET_ID   腾讯云 API 密钥 SecretId
    TENCENTCLOUD_SECRET_KEY  腾讯云 API 密钥 SecretKey
    SMS_SIGN_NAME            短信签名（控制台申请，如"校园智能助手"）
    SMS_TEMPLATE_ID          短信模板 ID（如 SMS_123456789）
    SMS_SDK_APP_ID           短信应用 SDKAppID（可选，但强烈建议填）
    SMS_REGION               地域，默认 ap-guangzhou

官方 API：https://cloud.tencent.com/document/api/382/55981
"""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import re
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from typing import Any

_ENDPOINT = "sms.tencentcloudapi.com"
_SERVICE = "sms"
_ACTION = "SendSms"
_VERSION = "2020-09-23"
_ALGORITHM = "TC3-HMAC-SHA256"

_MOBILE_RE = re.compile(r"^1[3-9]\d{9}$")


def sms_config() -> dict[str, Any]:
    """读取并汇总短信配置；不打印密钥明文。"""
    return {
        "secret_id": os.getenv("TENCENTCLOUD_SECRET_ID", "").strip(),
        "secret_key": os.getenv("TENCENTCLOUD_SECRET_KEY", "").strip(),
        "sign_name": os.getenv("SMS_SIGN_NAME", "").strip(),
        "template_id": os.getenv("SMS_TEMPLATE_ID", "").strip(),
        "sdk_app_id": os.getenv("SMS_SDK_APP_ID", "").strip(),
        "region": os.getenv("SMS_REGION", "ap-guangzhou").strip() or "ap-guangzhou",
    }


def sms_enabled() -> bool:
    """密钥与签名模板是否齐备——齐备才真实下发。"""
    cfg = sms_config()
    return all(cfg[k] for k in ("secret_id", "secret_key", "sign_name", "template_id"))


def normalize_phone(phone: str) -> str:
    """规范化手机号：接受 13800138000 / +8613800138000 / 8613800138000。

    返回带 +86 的 E.164 格式；非法号码抛 ValueError。
    """
    raw = (phone or "").strip().replace(" ", "").replace("-", "")
    if raw.startswith("+86"):
        raw = raw[3:]
    elif raw.startswith("86") and len(raw) == 13:
        raw = raw[2:]
    if not _MOBILE_RE.fullmatch(raw):
        raise ValueError("手机号格式不正确，请输入 11 位中国大陆手机号")
    return "+86" + raw


def _sha256_hex(msg: bytes) -> str:
    return hashlib.sha256(msg).hexdigest()


def _hmac_sha256(key: bytes, msg: str) -> bytes:
    return hmac.new(key, msg.encode("utf-8"), hashlib.sha256).digest()


def _tc3_authorization(secret_id: str, secret_key: str, payload: str, timestamp: int) -> tuple[str, str]:
    """构造 TC3-HMAC-SHA256 签名，返回 (Authorization, date)。"""
    date = datetime.fromtimestamp(timestamp, timezone.utc).strftime("%Y-%m-%d")

    canonical_headers = f"content-type:application/json; charset=utf-8\nhost:{_ENDPOINT}\n"
    signed_headers = "content-type;host"
    canonical_request = "\n".join(
        [
            "POST",
            "/",
            "",
            canonical_headers,
            signed_headers,
            _sha256_hex(payload.encode("utf-8")),
        ]
    )
    credential_scope = f"{date}/{_SERVICE}/tc3_request"
    string_to_sign = "\n".join(
        [
            _ALGORITHM,
            str(timestamp),
            credential_scope,
            _sha256_hex(canonical_request.encode("utf-8")),
        ]
    )

    secret_date = _hmac_sha256(("TC3" + secret_key).encode("utf-8"), date)
    secret_service = _hmac_sha256(secret_date, _SERVICE)
    secret_signing = _hmac_sha256(secret_service, "tc3_request")
    signature = hmac.new(secret_signing, string_to_sign.encode("utf-8"), hashlib.sha256).hexdigest()

    authorization = (
        f"{_ALGORITHM} Credential={secret_id}/{credential_scope}, "
        f"SignedHeaders={signed_headers}, Signature={signature}"
    )
    return authorization, date


def send_verification_code(phone: str, code: str, timeout: int = 15) -> dict[str, Any]:
    """发送验证码。

    Returns:
        {"ok": True, "demo": False, "phone": "+86...", "request_id": "..."}
        演示模式下返回 {"ok": True, "demo": True, ...}，由路由层决定是否回显 dev_code。

    Raises:
        ValueError: 手机号非法。
        RuntimeError: 真实下发失败（含腾讯云返回的错误码）。
    """
    e164 = normalize_phone(phone)
    cfg = sms_config()
    if not sms_enabled():
        return {"ok": True, "demo": True, "phone": e164, "request_id": ""}

    body: dict[str, Any] = {
        "PhoneNumberSet": [e164],
        "TemplateID": cfg["template_id"],
        "SignName": cfg["sign_name"],
        "TemplateParamSet": [str(code)],
    }
    if cfg["sdk_app_id"]:
        body["SmsSdkAppId"] = cfg["sdk_app_id"]
    payload = json.dumps(body, ensure_ascii=False, separators=(",", ":"))
    timestamp = int(time.time())
    authorization, _ = _tc3_authorization(cfg["secret_id"], cfg["secret_key"], payload, timestamp)

    headers = {
        "Authorization": authorization,
        "Content-Type": "application/json; charset=utf-8",
        "Host": _ENDPOINT,
        "X-TC-Action": _ACTION,
        "X-TC-Timestamp": str(timestamp),
        "X-TC-Version": _VERSION,
        "X-TC-Region": cfg["region"],
    }
    req = urllib.request.Request(
        f"https://{_ENDPOINT}/",
        data=payload.encode("utf-8"),
        headers=headers,
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            result = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", "replace")[:300]
        raise RuntimeError(f"腾讯云短信接口 HTTP {exc.code}：{detail}") from exc
    except urllib.error.URLError as exc:
        raise RuntimeError(f"无法连接腾讯云短信接口：{exc.reason}") from exc

    response = result.get("Response", {})
    if "Error" in response:
        err = response["Error"]
        raise RuntimeError(f"腾讯云短信下发失败：{err.get('Code', 'Unknown')} {err.get('Message', '')}")

    request_id = response.get("RequestId", "")
    statuses = response.get("SendStatusSet") or []
    if not statuses:
        raise RuntimeError("腾讯云短信未返回发送状态，请检查模板与签名配置")
    status = statuses[0]
    if str(status.get("Code", "")) != "Ok":
        raise RuntimeError(f"短信发送失败：{status.get('Code')} {status.get('Message', '')}")

    return {"ok": True, "demo": False, "phone": e164, "request_id": request_id}
