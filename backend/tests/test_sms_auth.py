"""手机号注册/登录全流程测试（不加载检索主链路）。

用 FastAPI TestClient 只挂载 auth_router，避免触发 engine 的模型加载。
所有测试用随机手机号，不污染真实数据。
"""

from __future__ import annotations

import uuid

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.db import init_db
from app.routes_auth import router as auth_router
from app.sms import normalize_phone, sms_config, sms_enabled

init_db()
app = FastAPI()
app.include_router(auth_router)
client = TestClient(app)


def _phone() -> str:
    return "139" + f"{uuid.uuid4().int % 10**8:08d}"


def _register_body(phone: str, code: str, password: str = "MyPass@123") -> dict:
    return {
        "phone": phone,
        "code": code,
        "password": password,
        "name": "测试同学",
        "college": "信息学院",
        "grade": "2025",
        "student_id": "S" + phone[-6:],
    }


def test_normalize_phone_accepts_common_formats():
    assert normalize_phone("13800138000") == "+8613800138000"
    assert normalize_phone("+8613800138000") == "+8613800138000"
    assert normalize_phone("8613800138000") == "+8613800138000"


def test_normalize_phone_rejects_invalid():
    with pytest.raises(ValueError):
        normalize_phone("12345")
    with pytest.raises(ValueError):
        normalize_phone("abcdefghijk")


def test_sms_mode_is_config_driven():
    # 未配置密钥时应为演示模式；配置读取不应抛异常
    cfg = sms_config()
    assert isinstance(cfg, dict)
    assert isinstance(sms_enabled(), bool)


def test_send_code_demo_returns_dev_code():
    if sms_enabled():
        pytest.skip("真实短信模式下不回显验证码")
    r = client.post("/api/auth/sms/send", json={"phone": _phone(), "purpose": "register"})
    assert r.status_code == 200
    data = r.json()
    assert data["demo"] is True
    assert len(data["dev_code"]) == 6


def test_send_code_rate_limit():
    if sms_enabled():
        pytest.skip("真实短信模式下避免消耗额度")
    phone = _phone()
    assert client.post("/api/auth/sms/send", json={"phone": phone, "purpose": "register"}).status_code == 200
    r2 = client.post("/api/auth/sms/send", json={"phone": phone, "purpose": "register"})
    assert r2.status_code == 429


def test_register_with_wrong_code_rejected():
    phone = _phone()
    code = "000000" if sms_enabled() else client.post(
        "/api/auth/sms/send", json={"phone": phone, "purpose": "register"}
    ).json()["dev_code"]
    wrong = "111111" if code == "000000" else "000000"
    r = client.post("/api/auth/sms/register", json=_register_body(phone, wrong))
    assert r.status_code == 400


def test_full_register_then_password_login():
    if sms_enabled():
        pytest.skip("真实短信模式下不自动注册")
    phone = _phone()
    send = client.post("/api/auth/sms/send", json={"phone": phone, "purpose": "register"})
    assert send.status_code == 200
    code = send.json()["dev_code"]

    reg = client.post("/api/auth/sms/register", json=_register_body(phone, code))
    assert reg.status_code == 200
    data = reg.json()
    assert data["token"]
    assert data["user"]["phone"] == "+" + "86" + phone
    assert data["user"]["name"] == "测试同学"

    # 手机号 + 密码登录
    login = client.post("/api/auth/sms/login", json={"phone": phone, "password": "MyPass@123"})
    assert login.status_code == 200
    assert login.json()["token"]

    # /me 带 token 能取到手机号
    me = client.get("/api/auth/me", headers={"Authorization": "Bearer " + data["token"]})
    assert me.status_code == 200
    assert me.json()["user"]["phone"] == "+" + "86" + phone


def test_wrong_password_and_unregistered_phone_rejected():
    phone = _phone()
    r1 = client.post("/api/auth/sms/login", json={"phone": phone, "password": "wrong"})
    assert r1.status_code == 401

    if sms_enabled():
        pytest.skip("真实短信模式下不自动注册")
    send = client.post("/api/auth/sms/send", json={"phone": phone, "purpose": "register"})
    code = send.json()["dev_code"]
    assert client.post("/api/auth/sms/register", json=_register_body(phone, code)).status_code == 200
    r2 = client.post("/api/auth/sms/login", json={"phone": phone, "password": "wrong"})
    assert r2.status_code == 401


def test_duplicate_phone_register_rejected():
    if sms_enabled():
        pytest.skip("真实短信模式下不自动注册")
    phone = _phone()
    send = client.post("/api/auth/sms/send", json={"phone": phone, "purpose": "register"})
    code = send.json()["dev_code"]
    assert client.post("/api/auth/sms/register", json=_register_body(phone, code)).status_code == 200
    r = client.post("/api/auth/sms/register", json=_register_body(phone, "123456"))
    assert r.status_code == 400
