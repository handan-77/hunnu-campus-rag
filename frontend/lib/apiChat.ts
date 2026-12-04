/** 会话与消息 API：列表/CRUD/发送/流式/重新生成/反馈（P2 拆分自 api.ts）。 */
import {
  BASE,
  ApiError,
  clearSession,
  getToken,
  jsonBody,
  request,
  type Conversation,
  type ConversationMessages,
  type MessageResult,
} from "./apiCore";
import type { Message, Source } from "./mock";

export function listConversations(includeArchived = false) {
  return request<Conversation[]>(
    `/api/conversations${includeArchived ? "?include_archived=true" : ""}`
  );
}

/** 置顶 / 重命名 / 归档 / 恢复（P0-6） */
export function patchConversation(
  id: string,
  patch: { title?: string; pinned?: boolean; archived?: boolean }
) {
  return request<Conversation>(
    `/api/conversations/${encodeURIComponent(id)}`,
    {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(patch),
    }
  );
}

export function createConversation(title?: string) {
  return request<Conversation>("/api/conversations", jsonBody(title ? { title } : {}));
}

export function getMessages(id: string) {
  return request<ConversationMessages>(
    `/api/conversations/${encodeURIComponent(id)}/messages`
  );
}

export function deleteConversation(id: string) {
  return request<{ ok: boolean }>(
    `/api/conversations/${encodeURIComponent(id)}`,
    { method: "DELETE" }
  );
}

export function postMessage(
  id: string,
  question: string,
  deepThink = false,
  anchorMessageId?: number | null
) {
  return request<MessageResult>(
    `/api/conversations/${encodeURIComponent(id)}/messages`,
    jsonBody({
      question,
      deep_think: deepThink,
      ...(anchorMessageId ? { anchor_message_id: anchorMessageId } : {}),
    })
  );
}

/** 真·重新生成：让后端按该条回答对应的提问重跑，原地覆盖（P0-1） */
export function regenerateMessage(convId: string, messageId: number) {
  return request<MessageResult & { question: string }>(
    `/api/conversations/${encodeURIComponent(convId)}/messages/${messageId}/regenerate`,
    { method: "POST" }
  );
}

/* ---------- 流式回答（SSE，P1-5） ---------- */

export type StreamHandlers = {
  /** 阶段提示，例如「正在检索校园知识库」 */
  onStage?: (text: string) => void;
  /** 来源提前下发：右侧证据栏可以在正文之前渲染 */
  onSources?: (sources: Source[], thinkingSteps: string[]) => void;
  /** 正文增量 */
  onDelta?: (text: string) => void;
  /** 已推送的内容作废，需要整体替换 */
  onReset?: () => void;
  /** 完成，携带与整段接口一致的 message / conversation */
  onDone?: (result: MessageResult) => void;
};

/**
 * 流式提问：用 fetch + ReadableStream 消费 SSE。
 *
 * 失败时抛出 ApiError（带 request_id），调用方可退化为非流式 postMessage，
 * 这样即使中间层缓冲了 SSE，用户也能拿到答案。
 */
export async function streamMessage(
  id: string,
  question: string,
  deepThink: boolean,
  handlers: StreamHandlers,
  anchorMessageId?: number | null
): Promise<MessageResult> {
  const token = getToken();
  let res: Response;
  try {
    res = await fetch(`${BASE}/api/conversations/${encodeURIComponent(id)}/messages/stream`, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        Accept: "text/event-stream",
        ...(token ? { Authorization: `Bearer ${token}` } : {}),
      },
      body: JSON.stringify({
        question,
        deep_think: deepThink,
        ...(anchorMessageId ? { anchor_message_id: anchorMessageId } : {}),
      }),
    });
  } catch {
    throw new ApiError(0, "无法连接服务器，请确认后端服务已启动");
  }

  if (!res.ok || !res.body) {
    let detail = `请求失败（${res.status}）`;
    const rid = res.headers.get("X-Request-ID") ?? "";
    try {
      const data = await res.json();
      if (typeof data?.message === "string") detail = data.message;
      else if (typeof data?.detail === "string") detail = data.detail;
    } catch {
      // 忽略非 JSON 响应
    }
    if (rid) detail = `${detail}（追踪号 ${rid.slice(-8)}）`;
    if (res.status === 401 && typeof window !== "undefined") {
      clearSession();
      if (window.location.pathname !== "/login") window.location.href = "/login";
    }
    throw new ApiError(res.status, detail, rid);
  }

  const reader = res.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  let event = "";
  let dataLines: string[] = [];
  let done: MessageResult | null = null;
  let streamError = "";

  const dispatch = () => {
    if (!event) return;
    const raw = dataLines.join("\n");
    let payload: unknown = {};
    if (raw) {
      try {
        payload = JSON.parse(raw);
      } catch {
        payload = {};
      }
    }
    const p = payload as Record<string, unknown>;
    switch (event) {
      case "stage":
        handlers.onStage?.(String(p.text ?? ""));
        break;
      case "sources":
        handlers.onSources?.(
          (p.sources as Source[]) ?? [],
          (p.thinking_steps as string[]) ?? []
        );
        break;
      case "delta":
        handlers.onDelta?.(String(p.text ?? ""));
        break;
      case "reset":
        handlers.onReset?.();
        break;
      case "done":
        done = payload as MessageResult;
        handlers.onDone?.(done);
        break;
      case "error":
        streamError = String(p.message ?? "生成失败");
        break;
      default:
        break;
    }
    event = "";
    dataLines = [];
  };

  try {
    for (;;) {
      const { done: eof, value } = await reader.read();
      if (eof) break;
      buffer += decoder.decode(value, { stream: true });
      let idx = buffer.indexOf("\n");
      while (idx !== -1) {
        const line = buffer.slice(0, idx).replace(/\r$/, "");
        buffer = buffer.slice(idx + 1);
        if (line === "") {
          dispatch();
        } else if (line.startsWith("event:")) {
          event = line.slice(6).trim();
        } else if (line.startsWith("data:")) {
          dataLines.push(line.slice(5).replace(/^ /, ""));
        }
        idx = buffer.indexOf("\n");
      }
    }
    // 尾部残留（服务端未以空行结尾时兜底）
    if (buffer.trim()) {
      if (buffer.startsWith("data:")) dataLines.push(buffer.slice(5).trim());
      dispatch();
    }
  } finally {
    try {
      reader.releaseLock();
    } catch {
      // 已释放则忽略
    }
  }

  if (streamError) throw new ApiError(503, streamError);
  if (!done) throw new ApiError(503, "流式响应未正常结束");
  return done;
}

/** 有用/没用落库，value 传 "" 表示取消（P0-2） */
export function patchFeedback(messageId: number, value: "" | "up" | "down") {
  return request<{ ok: boolean; id: number; feedback: string }>(
    `/api/messages/${messageId}/feedback`,
    {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ value }),
    }
  );
}

/* ---------- 3.4 导入 ---------- */
