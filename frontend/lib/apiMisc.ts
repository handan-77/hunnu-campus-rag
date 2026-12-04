/** 其余业务 API：导入/知识库/个人中心/通知/服务/工单/搜索/OAuth/FAQ/附件（P2 拆分自 api.ts）。 */
import {
  BASE,
  ApiError,
  clearSession,
  getToken,
  jsonBody,
  request,
  setSession,
  type User,
} from "./apiCore";

export type ImportSourceType = "wechat" | "qq" | "markdown" | "txt" | "csv" | "auto";

export type ImportPreview = {
  source_type: string;
  rows: number;
  detected_columns: Record<string, string> | string[];
  sample: { speaker: string; time: string; text: string }[];
  warnings: string[];
};

export type ImportRecord = {
  id: string;
  filename: string;
  source_type: string;
  rows: number;
  chunks: number;
  status: string;
  created_at: string;
};

export type ImportCommit = {
  record_id: string;
  filename: string;
  source_type: string;
  rows: number;
  chunks: number;
  status: string;
  created_at: string;
  duplicated: boolean;
};

const formData = (fields: Record<string, string>, file: File) => {
  const fd = new FormData();
  fd.append("file", file);
  for (const [k, v] of Object.entries(fields)) fd.append(k, v);
  return fd;
};

export function previewImport(file: File, sourceType: ImportSourceType) {
  // FormData 由浏览器设置 Content-Type，不能手动设 JSON header
  return request<ImportPreview>("/api/import/preview", {
    method: "POST",
    body: formData({ source_type: sourceType }, file),
  });
}

export function commitImport(file: File, sourceType: ImportSourceType, consent: boolean) {
  return request<ImportCommit>("/api/import/commit", {
    method: "POST",
    body: formData({ source_type: sourceType, consent: String(consent) }, file),
  });
}

/** 剪贴板 / 粘贴文本导入：走 /api/import/text，与文件导入同一套解析链路。 */
export function commitImportText(text: string, title: string) {
  return request<ImportCommit>("/api/import/text", {
    method: "POST",
    body: JSON.stringify({ text, title }),
    headers: { "Content-Type": "application/json" },
  });
}

export function listImportRecords() {
  return request<ImportRecord[]>("/api/import/records");
}

export function deleteImportRecord(id: string) {
  return request<{ ok: boolean }>(`/api/import/records/${encodeURIComponent(id)}`, {
    method: "DELETE",
  });
}

/* ---------- 3.3 知识库 ---------- */

export type KbStats = {
  collection: string;
  chunk_total: number;
  chunk_full_text: number;
  chunk_metadata_only: number;
  source_total: number;
  source_with_body: number;
  chunk_length: Record<string, number>;
  categories: { category: string; chunks: number; metadata_only_chunks: number }[];
};

export type KbSource = {
  title: string;
  category: string;
  chunks: number;
  content_status: "full_text" | "metadata_only" | string;
  updated_at: string;
  source_url: string;
};

export type KbSourcePage = {
  total: number;
  page: number;
  size: number;
  items: KbSource[];
};

export function getKbStats() {
  return request<KbStats>("/api/kb/stats");
}

export function getKbSources(params: {
  category?: string;
  q?: string;
  page?: number;
  size?: number;
}) {
  const sp = new URLSearchParams();
  if (params.category) sp.set("category", params.category);
  if (params.q) sp.set("q", params.q);
  if (params.page) sp.set("page", String(params.page));
  if (params.size) sp.set("size", String(params.size));
  const qs = sp.toString();
  return request<KbSourcePage>(`/api/kb/sources${qs ? `?${qs}` : ""}`);
}

/* ---------- 3.5 个人中心 ---------- */

export type Preferences = {
  deep_think_default: boolean;
  require_citation: boolean;
  refuse_without_source: boolean;
  isolate_personal_kb: boolean;
};

export type LogItem = { at: string; action: string; detail: string };

export function getPreferences() {
  return request<Preferences>("/api/profile/preferences");
}

export function patchPreferences(patch: Partial<Preferences>) {
  return request<Preferences>("/api/profile/preferences", {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(patch),
  });
}

export function getProfileLogs(limit = 50) {
  return request<LogItem[]>(`/api/profile/logs?limit=${limit}`);
}

export function deletePersonalKb() {
  return request<{ ok: boolean; removed_chunks: number }>("/api/profile/personal-kb", {
    method: "DELETE",
  });
}

export async function exportProfile(): Promise<void> {
  const token = getToken();
  const res = await fetch(`${BASE}/api/profile/export`, {
    headers: token ? { Authorization: `Bearer ${token}` } : {},
  });
  if (!res.ok) {
    let detail = `请求失败（${res.status}）`;
    try {
      const data = await res.json();
      if (typeof data?.detail === "string") detail = data.detail;
    } catch {
      // 保留兜底文案
    }
    if (res.status === 401) {
      clearSession();
      if (typeof window !== "undefined" && window.location.pathname !== "/login") {
        window.location.href = "/login";
      }
    }
    throw new ApiError(res.status, detail);
  }
  const blob = await res.blob();
  const disposition = res.headers.get("Content-Disposition") ?? "";
  const utf8 = disposition.match(/filename\*=UTF-8''([^;]+)/i);
  const filename = utf8
    ? decodeURIComponent(utf8[1])
    : disposition.match(/filename="?([^";]+)"?/i)?.[1] ?? "校园智能助手-数据导出.zip";
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  URL.revokeObjectURL(url);
}

/* ---------- 3.6 通知中心（P0-7） ---------- */

export type Notification = {
  id: string;
  title: string;
  body: string;
  kind: string;
  read: boolean;
  created_at: string;
};

export function listNotifications() {
  return request<{ items: Notification[]; unread: number }>("/api/notifications");
}

export function readNotifications(ids?: string[]) {
  return request<{ ok: boolean }>("/api/notifications/read", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(ids ? { ids } : { all: true }),
  });
}

/* ---------- 3.7 校园服务与工单（P0-5 / P1-1 / P1-2） ---------- */

export type ServiceSummary = { slug: string; title: string; summary: string };

export type ServiceDetail = {
  slug: string;
  title: string;
  summary: string;
  columns: string[];
  rows: string[][];
  notes: string[];
  gpa?: string;
  actions: {
    label: string;
    ticket_type?: string;
    ticket_name?: string;
    form?: boolean;
  }[];
};

export function listServices() {
  return request<ServiceSummary[]>("/api/services");
}

export function getService(slug: string) {
  return request<ServiceDetail>(`/api/services/${encodeURIComponent(slug)}`);
}

export type Ticket = {
  id: string;
  service_slug: string;
  name: string;
  type: string;
  detail: string;
  status: "待处理" | "处理中" | "已完成" | "已取消" | string;
  created_at: string;
  updated_at: string;
};

export function listTickets() {
  return request<Ticket[]>("/api/tickets");
}

export function createTicket(body: { service_slug?: string; name: string; type?: string; detail?: string }) {
  return request<Ticket>("/api/tickets", jsonBody(body));
}

export function ticketAction(id: string, action: "progress" | "cancel" | "renew" | "rebook", detail = "") {
  return request<{ ok?: boolean; new_ticket?: Ticket; message: string }>(
    `/api/tickets/${encodeURIComponent(id)}/action`,
    jsonBody({ action, detail })
  );
}

/* ---------- 3.8 全局搜索（P1-3） ---------- */

export type SearchResult = {
  conversations: { id: string; title: string; snippet: string; updated_at: string }[];
  docs: { title: string; slug: string; snippet: string }[];
  actions: { label: string; href: string }[];
};

export function globalSearch(q: string) {
  return request<SearchResult>(`/api/search?q=${encodeURIComponent(q)}`);
}

/* ---------- 3.9 OAuth 开关（P0-1） ---------- */

export type OAuthProvider = {
  provider: "wechat" | "qq" | string;
  enabled: boolean;
  client_id: string;
  has_secret?: boolean;
  note: string;
};

export function getOAuthConfig() {
  return request<OAuthProvider[]>("/api/oauth/config");
}

export function oauthStart(provider: string) {
  return request<{ authorize_url: string }>(
    `/api/oauth/${encodeURIComponent(provider)}/start?redirect_uri=${encodeURIComponent(
      typeof window !== "undefined" ? window.location.origin + "/login" : ""
    )}`
  );
}

/** 用回调页拿到的 code 换取本系统登录态 */
export function oauthCallback(provider: string, code: string) {
  return request<{ token: string; user: User }>(
    `/api/oauth/${encodeURIComponent(provider)}/callback`,
    jsonBody({
      code,
      redirect_uri: typeof window !== "undefined" ? window.location.origin + "/login" : "",
    }),
    true
  ).then((data) => {
    setSession(data.token, data.user);
    return data.user;
  });
}

export type FaqItem = { q: string; a: string; href: string; kind: "service" | "guide" };

/** FAQ 与兜底引导：service 类为服务演示数据，guide 类只给提问建议。 */
export function listFaq() {
  return request<FaqItem[]>("/api/faq");
}

/** XHR 上传（带进度回调）：附件走 /api/import/commit 入个人知识库，AI 可引用。 */
export function uploadAttachment(
  file: File,
  onProgress: (percent: number) => void,
  sourceType: "auto" | "txt" | "csv" | "markdown" = "auto"
): Promise<ImportCommit> {
  return new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest();
    xhr.open("POST", `${BASE}/api/import/commit`);
    xhr.setRequestHeader("Authorization", `Bearer ${getToken() ?? ""}`);
    xhr.upload.onprogress = (e) => {
      if (e.lengthComputable) onProgress(Math.round((e.loaded / e.total) * 100));
    };
    xhr.onerror = () => reject(new ApiError(0, "网络错误，上传失败"));
    xhr.onload = () => {
      if (xhr.status >= 200 && xhr.status < 300) {
        try {
          resolve(JSON.parse(xhr.responseText) as ImportCommit);
        } catch {
          reject(new ApiError(xhr.status, "响应解析失败"));
        }
      } else {
        let detail = `上传失败（${xhr.status}）`;
        try {
          const data = JSON.parse(xhr.responseText);
          if (typeof data?.detail === "string") detail = data.detail;
        } catch {
          // 保留兜底
        }
        reject(new ApiError(xhr.status, detail));
      }
    };
    const fd = new FormData();
    fd.append("file", file);
    fd.append("source_type", sourceType);
    fd.append("consent", "true");
    xhr.send(fd);
  });
}
