/**
 * API 基础层：BASE、类型、ApiError、会话缓存、request 封装（P2 拆分自 api.ts）。
 * 各业务模块（apiAuth / apiChat / apiMisc）从这里取请求工具；
 * 业务代码仍然只 import "@/lib/api"（里面 re-export 全部）。
 */

export const BASE = process.env.NEXT_PUBLIC_API_BASE ?? "http://127.0.0.1:8000";
const TOKEN_KEY = "campus_token";
const USER_KEY = "campus_user";

import type { Message } from "./mock";

export type User = {
  id: string;
  username: string;
  name: string;
  college: string;
  grade: string;
  student_id: string;
  email: string;
  avatar_text: string;
  /** 自定义头像（data URL 或外链）；空则前端用 avatar_text 首字 */
  avatar?: string;
  created_at: string;
};

export type Conversation = {
  id: string;
  title: string;
  group: "今天" | "昨天" | "更早" | string;
  updated_at: string;
  source_count: number;
  pinned?: boolean;
  archived?: boolean;
};

export type ConversationMessages = {
  id: string;
  title: string;
  messages: Message[];
};

export type MessageResult = {
  message: Message;
  conversation: { id: string; title: string; updated_at: string; source_count: number };
};

export class ApiError extends Error {
  status: number;
  detail: string;
  /** 后端 request_id，报错时显示后 8 位，方便对着服务端日志查（P0-4） */
  requestId: string;
  code: string;
  constructor(status: number, detail: string, requestId = "", code = "") {
    super(detail);
    this.status = status;
    this.detail = detail;
    this.requestId = requestId;
    this.code = code;
    this.name = "ApiError";
  }
}

/* ---------- 本地会话 ---------- */

export function getToken(): string | null {
  if (typeof window === "undefined") return null;
  return window.localStorage.getItem(TOKEN_KEY);
}

export function setSession(token: string, user: User): void {
  window.localStorage.setItem(TOKEN_KEY, token);
  window.localStorage.setItem(USER_KEY, JSON.stringify(user));
}

export function setCachedUser(user: User): void {
  window.localStorage.setItem(USER_KEY, JSON.stringify(user));
}

export function getCachedUser(): User | null {
  if (typeof window === "undefined") return null;
  try {
    const raw = window.localStorage.getItem(USER_KEY);
    return raw ? (JSON.parse(raw) as User) : null;
  } catch {
    return null;
  }
}

export function clearSession(): void {
  if (typeof window === "undefined") return;
  window.localStorage.removeItem(TOKEN_KEY);
  window.localStorage.removeItem(USER_KEY);
}

/* ---------- 统一请求 ---------- */

export async function request<T>(path: string, init?: RequestInit, anonymous = false): Promise<T> {
  const headers: Record<string, string> = {
    ...((init?.headers as Record<string, string>) ?? {}),
  };
  if (!anonymous) {
    const token = getToken();
    if (token) headers.Authorization = `Bearer ${token}`;
  }

  let res: Response;
  try {
    res = await fetch(`${BASE}${path}`, { ...init, headers });
  } catch {
    throw new ApiError(0, "无法连接服务器，请确认后端服务已启动");
  }

  if (!res.ok) {
    let detail = `请求失败（${res.status}）`;
    let rid = res.headers.get("X-Request-ID") ?? "";
    let code = "";
    try {
      const data = await res.json();
      // 新信封 {code, message, request_id}；旧格式 {detail}
      if (typeof data?.message === "string" && data.message) detail = data.message;
      else if (typeof data?.detail === "string") detail = data.detail;
      if (typeof data?.request_id === "string") rid = data.request_id;
      if (typeof data?.code === "string") code = data.code;
    } catch {
      // 后端未返回 JSON 时保留兜底文案
    }
    if (rid) detail = `${detail}（追踪号 ${rid.slice(-8)}）`;
    if (res.status === 401 && !anonymous && typeof window !== "undefined") {
      clearSession();
      if (window.location.pathname !== "/login") {
        window.location.href = "/login";
      }
    }
    throw new ApiError(res.status, detail, rid, code);
  }

  if (res.status === 204) return undefined as T;
  return (await res.json()) as T;
}

export const jsonBody = (body: unknown): RequestInit => ({
  method: "POST",
  headers: { "Content-Type": "application/json" },
  body: JSON.stringify(body),
});

/* ---------- 3.1 认证 ---------- */
