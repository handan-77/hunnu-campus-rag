/** 认证相关 API（P2 拆分自 api.ts）。 */
import {
  ApiError,
  clearSession,
  getToken,
  jsonBody,
  request,
  setSession,
  setCachedUser,
  type User,
} from "./apiCore";

export type RegisterBody = {
  username: string;
  password: string;
  name: string;
  college: string;
  grade: string;
  student_id: string;
};

export function register(body: RegisterBody) {
  return request<{ token: string; user: User }>("/api/auth/register", jsonBody(body), true).then(
    (data) => {
      setSession(data.token, data.user);
      return data.user;
    }
  );
}

export function login(username: string, password: string) {
  return request<{ token: string; user: User }>(
    "/api/auth/login",
    jsonBody({ username, password }),
    true
  ).then((data) => {
    setSession(data.token, data.user);
    return data.user;
  });
}

/* ---------- 验证码登录（学号/邮箱 + 6 位验证码） ---------- */

export type CodeRequestResult = {
  ok: boolean;
  demo: boolean;
  expires_in: number;
  registered: boolean;
  dev_code?: string;
};

export function requestLoginCode(account: string) {
  return request<CodeRequestResult>("/api/auth/code/request", jsonBody({ account }), true);
}

export function loginWithCode(account: string, code: string) {
  return request<{ token: string; user: User; created: boolean }>(
    "/api/auth/code/login",
    jsonBody({ account, code }),
    true
  ).then((data) => {
    setSession(data.token, data.user);
    return data;
  });
}

/* ---------- 手机号 + 腾讯云短信（注册后发现金密码登录） ---------- */

export type SmsSendResult = {
  ok: boolean;
  demo: boolean;
  expires_in: number;
  registered: boolean;
  dev_code?: string;
};

export function sendSmsCode(phone: string, purpose: "register" | "login" = "register") {
  return request<SmsSendResult>("/api/auth/sms/send", jsonBody({ phone, purpose }), true);
}

export type SmsRegisterBody = {
  phone: string;
  code: string;
  password: string;
  name: string;
  college: string;
  grade: string;
  student_id: string;
};

export function registerWithSms(body: SmsRegisterBody) {
  return request<{ token: string; user: User }>(
    "/api/auth/sms/register",
    jsonBody(body),
    true
  ).then((data) => {
    setSession(data.token, data.user);
    return data.user;
  });
}

export function loginWithSms(phone: string, password: string) {
  return request<{ token: string; user: User }>(
    "/api/auth/sms/login",
    jsonBody({ phone, password }),
    true
  ).then((data) => {
    setSession(data.token, data.user);
    return data.user;
  });
}

/* ---------- 邮箱 + SMTP 验证码（注册后邮箱密码登录） ---------- */

export type EmailSendResult = {
  ok: boolean;
  demo: boolean;
  expires_in: number;
  registered: boolean;
  dev_code?: string;
};

export function sendEmailCode(email: string, purpose: "register" | "login" = "register") {
  return request<EmailSendResult>("/api/auth/email/send", jsonBody({ email, purpose }), true);
}

export type EmailRegisterBody = {
  email: string;
  code: string;
  password: string;
  name: string;
  college: string;
  grade: string;
  student_id: string;
};

export function registerWithEmail(body: EmailRegisterBody) {
  return request<{ token: string; user: User }>(
    "/api/auth/email/register",
    jsonBody(body),
    true
  ).then((data) => {
    setSession(data.token, data.user);
    return data.user;
  });
}

export function loginWithEmail(email: string, password: string) {
  return request<{ token: string; user: User }>(
    "/api/auth/email/login",
    jsonBody({ email, password }),
    true
  ).then((data) => {
    setSession(data.token, data.user);
    return data.user;
  });
}

export function getMe() {
  return request<{ user: User }>("/api/auth/me").then((data) => {
    setCachedUser(data.user);
    return data.user;  });
}

export function patchMe(patch: Partial<Pick<User, "name" | "college" | "grade" | "student_id" | "email" | "avatar">>) {
  return request<{ user: User }>("/api/auth/me", {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(patch),
  }).then((data) => {
    setCachedUser(data.user);
    return data.user;
  });
}

export async function logout(): Promise<void> {
  try {
    await request<{ ok: boolean }>("/api/auth/logout", { method: "POST" });
  } finally {
    clearSession();
  }
}

/* ---------- 3.2 会话与消息 ---------- */
