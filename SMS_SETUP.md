# 手机号注册 + 腾讯云短信配置指南

## 功能说明

登录页「手机号」标签页：

- **注册**：手机号 → 短信验证码 → 填写姓名/学院/年级/学号 → 设置密码 → 完成注册
- **登录**：手机号 + 注册时设置的密码
- 验证码只用于验证手机号归属，5 分钟有效，60 秒内只能发一次，每天最多 10 次

## 两种模式（自动切换，无需改代码）

| 模式 | 触发条件 | 行为 |
|---|---|---|
| **演示模式** | 未配置密钥/签名/模板 | 验证码固定 `123456`，前端直接回显并自动填入，不发真实短信 |
| **真实模式** | 4 项配置全部填齐 | 调用腾讯云 SMS 真实下发，响应里**不回显**验证码 |

配置只读环境变量，密钥不会写进日志或返回给前端。

## 接入步骤

### 1. 腾讯云控制台准备

1. 注册/登录腾讯云，进入 [短信控制台](https://console.cloud.tencent.com/smsv2)
2. **申请签名**：`国内短信 → 签名管理 → 创建签名`
   - 个人主体通常无法申请国内短信签名；需要企业营业执照，或已备案的公众号/小程序/APP
   - 签名名称示例：`校园智能助手`（审核通过后才能用）
3. **申请模板**：`国内短信 → 正文模板管理 → 创建模板`
   - 模板内容必须包含一个验证码变量，例如：`您的验证码为{1}，5分钟内有效，请勿泄露。`
   - 审核通过后拿到 `SMS_xxxxxxxx` 形式的模板 ID
4. **创建 API 密钥**：`访问管理 → API 密钥管理 → 创建密钥`
   - 强烈建议用**子账号**，只授予 `QcloudSMSFullAccess` 权限，不要用主账号密钥
5. （可选）创建短信应用，拿到 SDKAppID

> ⚠️ 签名和模板审核通常 1–2 个工作日。审核期间的空档，系统保持演示模式，不影响开发调试。

### 2. 填写配置

在 `campus_rag_v2/backend/` 下创建 `.env` 文件（可从 `.env.example` 复制），填入：

```ini
TENCENTCLOUD_SECRET_ID=AKIDxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx
TENCENTCLOUD_SECRET_KEY=xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx
SMS_SIGN_NAME=校园智能助手
SMS_TEMPLATE_ID=SMS_xxxxxxxx
SMS_SDK_APP_ID=1400xxxxxxxx
```

前 4 项必填，缺一项都会退回演示模式。`SMS_SDK_APP_ID` 可选但建议填。

### 3. 重启服务

修改 `.env` 后必须重启后端服务才会生效。重启后调用：

```bash
curl http://localhost:8000/api/health
```

再打开登录页「手机号」标签，输入真实手机号发码测试。

## 验证是否切到真实模式

调用发码接口，看响应里的 `demo` 字段：

```bash
curl -X POST http://localhost:8000/api/auth/sms/send \
  -H "Content-Type: application/json" \
  -d '{"phone":"13800138000","purpose":"register"}'
```

- `"demo": true` → 仍在演示模式，检查 4 项配置是否填齐
- `"demo": false` 且无 `dev_code` → 已切真实模式，手机应收到短信

## 常见问题

| 现象 | 原因 / 处理 |
|---|---|
| `demo: true` 但已填配置 | 检查 `.env` 是否在 `backend/` 目录、变量名是否拼对、是否重启了服务 |
| 接口返回 502 `FailedOperation.SignatureIncorrect` | 签名名称与审核通过的不一致，或签名未审核通过 |
| `FailedOperation.TemplateIncorrect` | 模板 ID 错误或模板未审核通过 |
| `LimitExceeded.PhoneNumberDailyLimit` | 腾讯云账号当日发送量达上限，或触发了频率限制 |
| 收不到短信 | 检查手机号是否正确、模板变量 `{1}` 是否对应验证码参数、腾讯云账户余额是否充足 |

## 安全说明

- 验证码存 `login_codes` 表，5 分钟过期，验证后即删；错误 5 次强制作废
- 真实模式下验证码不回显，避免被爬虫批量注册
- 手机号在数据库存 `+86` 格式，建了唯一索引防重复注册
- 密码用 PBKDF2-SHA256 + 随机盐存储，不存明文
