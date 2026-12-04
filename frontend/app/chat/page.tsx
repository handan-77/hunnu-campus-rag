"use client";

import { Suspense, useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { TopBar } from "@/components/TopBar";
import { Icon } from "@/components/icons";
import type { Message, Source } from "@/lib/mock";
import {
  createConversation,
  deleteConversation,
  getCachedUser,
  getMessages,
  getToken,
  listConversations,
  listFaq,
  patchConversation,
  patchFeedback,
  postMessage,
  regenerateMessage,
  streamMessage,
  type Conversation,
  type FaqItem,
  type MessageResult,
  type User,
} from "@/lib/api";
import { VoiceInput } from "@/components/VoiceInput";
import { AttachButton } from "@/components/AttachButton";
import { ConvSidebar } from "@/components/chat/ConvSidebar";
import { AssistantMessage } from "@/components/chat/AssistantMessage";
import { ThinkingBubble } from "@/components/chat/ThinkingBubble";
import { EvidencePanel } from "@/components/chat/EvidencePanel";

/** 对话页：会话列表、历史消息、发送消息全部走 /api/conversations，刷新后由后端恢复。
 *  useSearchParams 需在 Suspense 边界内使用，否则静态预渲染时 build 失败。 */
export default function ChatPage() {
  return (
    <Suspense fallback={null}>
      <ChatInner />
    </Suspense>
  );
}

function ChatInner() {
  const router = useRouter();
  const sp = useSearchParams();
  const [user, setUser] = useState<User | null>(null);

  const [conversations, setConversations] = useState<Conversation[]>([]);
  const [activeConv, setActiveConv] = useState<string>("");
  const [convTitle, setConvTitle] = useState("新对话");
  const [messages, setMessages] = useState<Message[]>([]);
  const [loadingList, setLoadingList] = useState(true);
  const [loadingMsgs, setLoadingMsgs] = useState(false);
  const [err, setErr] = useState("");

  const [input, setInput] = useState("");
  const [activeCite, setActiveCite] = useState<string | null>(null);
  const [chips, setChips] = useState<Set<string>>(new Set(["深度思考"]));
  const [thinking, setThinking] = useState(false);
  const [showVoice, setShowVoice] = useState(false);
  const [showArchived, setShowArchived] = useState(false);
  const [renaming, setRenaming] = useState<string | null>(null);
  const [renameText, setRenameText] = useState("");
  const [convFilter, setConvFilter] = useState("");
  /** 每条回答的「检索来源」详情展开状态（P1-5） */
  const [openMeta, setOpenMeta] = useState<Set<number>>(new Set());
  /** 当前选中查看来源的回答索引（点击消息切换右侧证据栏） */
  const [activeMsg, setActiveMsg] = useState<number | null>(null);
  /** 更多菜单 / 分享提示 */
  const [moreOpen, setMoreOpen] = useState(false);
  const [toast, setToast] = useState("");
  /** 每条回答的有用/没用反馈：按消息 index 存，加载历史时从后端回填，点击即落库（P0-2） */
  const [feedback, setFeedback] = useState<Record<number, "up" | "down">>({});
  /** 正在重新生成的消息 index（null 表示空闲） */
  const [regenAt, setRegenAt] = useState<number | null>(null);
  /** 流式生成：当前阶段提示与已接收正文（边收边渲染） */
  const [stage, setStage] = useState("");
  const [streamBuf, setStreamBuf] = useState("");
  /** P2-1 拒答后的 FAQ 兜底引导 */
  const [faq, setFaq] = useState<FaqItem[]>([]);
  const msgsRef = useRef<HTMLDivElement>(null);
  /** 服务页跳转注入的问句只自动发送一次（StrictMode 双调用 / effect 重跑都不会重发） */
  const autoSent = useRef(false);
  /** 首页跳转 /chat?c=<id> 只自动打开一次 */
  const autoOpened = useRef(false);

  const fail = (e: unknown) => setErr(e instanceof Error ? e.message : "请求失败，请稍后重试");

  /* ---------- 启动：鉴权 + 拉会话列表 + 服务页上下文注入 ---------- */
  useEffect(() => {
    if (!getToken()) {
      router.replace("/login");
      return;
    }
    setUser(getCachedUser());
    listConversations()
      .then((list) => setConversations(list))
      .catch(fail)
      .finally(() => setLoadingList(false));
    listFaq().then(setFaq).catch(() => {});

    // 从服务页跳转：/chat?s=<问句>&deep=1 → 自动建会话发送该问句
    const q = sp.get("s");
    const deep = sp.get("deep");
    if (!q || autoSent.current) return;
    autoSent.current = true;    // 立即清掉 URL 参数：刷新页面不会重复发送
    window.history.replaceState(null, "", window.location.pathname);
    if (deep === "1") setChips((prev) => new Set(prev).add("深度思考"));

    setErr("");
    setActiveCite(null);
    setThinking(true);
    setMessages([{ role: "user", text: q }]);
    (async () => {
      try {
        const created = await createConversation(q);
        setActiveConv(created.id);
        setConvTitle(created.title);
        setConversations((prev) => [created, ...prev]);
        const res = await postMessage(created.id, q, deep === "1");
        setMessages((prev) => [...prev, res.message]);
        setConvTitle(res.conversation.title);
        setConversations((prev) =>
          prev.map((c) =>
            c.id === created.id
              ? { ...c, title: res.conversation.title, source_count: res.conversation.source_count, updated_at: res.conversation.updated_at }
              : c
          )
        );
        if (res.message.sources?.[0]) setActiveCite(res.message.sources[0].id);
      } catch (e) {
        fail(e);
        // 发送失败：撤回乐观插入的用户消息
        setMessages((prev) => prev.filter((m) => !(m.role === "user" && m.text === q)));
      } finally {
        setThinking(false);
      }
    })();
  }, [router, sp]);

  /* ---------- 打开会话：从后端读历史消息 ---------- */
  const loadConv = useCallback(async (id: string) => {
    setActiveConv(id);
    setActiveCite(null);
    setActiveMsg(null);
    setErr("");
    setLoadingMsgs(true);
    try {
      const data = await getMessages(id);
      setConvTitle(data.title);
      setMessages(data.messages ?? []);
      // 回填已落库的有用/没用状态，刷新不丢（P0-2）
      const fb: Record<number, "up" | "down"> = {};
      (data.messages ?? []).forEach((m, i) => {
        if (m.feedback === "up" || m.feedback === "down") fb[i] = m.feedback;
      });
      setFeedback(fb);
    } catch (e) {
      fail(e);
    } finally {
      setLoadingMsgs(false);
    }
  }, []);

  /* ---------- 首页跳转 /chat?c=<会话id>：直接打开该会话（首页发送成功后落地） ---------- */
  useEffect(() => {
    const openId = sp.get("c");
    if (!openId || !getToken() || autoOpened.current) return;
    autoOpened.current = true;
    loadConv(openId);
  }, [sp, loadConv]);

  useEffect(() => {
    const el = msgsRef.current;
    if (el) el.scrollTop = el.scrollHeight;
  }, [messages, thinking]);

  const lastAssistant = useMemo(
    () => [...messages].reverse().find((m) => m.role === "assistant"),
    [messages]
  );
  /** 右侧证据栏跟随「当前选中回答」；未手动选择时默认展开最后一条回答。 */
  const focusMsg = useMemo(() => {
    if (activeMsg !== null) {
      const m = messages[activeMsg];
      if (m && m.role === "assistant") return m;
    }
    return lastAssistant;
  }, [activeMsg, messages, lastAssistant]);
  const sources: Source[] = focusMsg?.sources ?? [];
  /** 最后一条用户提问，用于「重新生成」回填 */
  const lastUserText = useMemo(
    () => [...messages].reverse().find((m) => m.role === "user")?.text ?? "",
    [messages]
  );

  /** 复制 / 分享 / 更多用到的纯文本 */
  const plainText = useCallback((text: string) => text.replace(/\{\{cite:(S\d+)\}\}/g, "[$1]"), []);

  const notify = useCallback((msg: string) => {
    setToast(msg);
    window.setTimeout(() => setToast(""), 2200);
  }, []);

  const copyText = useCallback(
    async (text: string) => {
      const plain = plainText(text);
      try {
        await navigator.clipboard.writeText(plain);
        notify("已复制到剪贴板");
      } catch {
        // 非 https / 无权限时退回到 execCommand
        const ta = document.createElement("textarea");
        ta.value = plain;
        document.body.appendChild(ta);
        ta.select();
        try {
          document.execCommand("copy");
          notify("已复制到剪贴板");
        } catch {
          notify("复制失败，请手动选择文本");
        }
        document.body.removeChild(ta);
      }
    },
    [notify, plainText]
  );

  /** 分享：优先系统分享面板，降级为复制问答链接 */
  const shareConv = useCallback(async () => {
    const url = `${window.location.origin}/chat?c=${encodeURIComponent(activeConv)}`;
    const title = convTitle || "校园智能助手对话";
    try {
      if (navigator.share) {
        await navigator.share({ title, text: `来自校园智能助手的对话：${title}`, url });
        return;
      }
    } catch {
      return; // 用户取消系统分享，不提示
    }
    await copyText(url);
    notify("已复制对话链接，可粘贴分享");
  }, [activeConv, convTitle, copyText, notify]);

  const downloadConv = useCallback(() => {
    const lines = messages.map((m) =>
      m.role === "user" ? `【我】${m.text}` : `【助手】${plainText(m.text)}`
    );
    const blob = new Blob([`${convTitle}\n\n${lines.join("\n\n")}`], { type: "text/plain;charset=utf-8" });
    const a = document.createElement("a");
    a.href = URL.createObjectURL(blob);
    a.download = `${convTitle || "对话"}.txt`;
    a.click();
    URL.revokeObjectURL(a.href);
    setMoreOpen(false);
    notify("已导出对话文本");
  }, [messages, convTitle, plainText, notify]);

  const send = async () => {
    const q = input.trim();
    if (!q || thinking) return;
    setErr("");
    setInput("");
    setActiveCite(null);
    setThinking(true);
    setStage("正在检索校园知识库…");
    setStreamBuf("");
    // P0-3：追问锚点。若用户正选中某条历史回答，就以它为自己的前文取上下文；
    // 否则（默认看最后一条）走会话末尾，行为与原来一致。
    const anchor =
      activeMsg !== null && messages[activeMsg]?.role === "assistant"
        ? messages[activeMsg]?.id
        : undefined;
    setMessages((prev) => [...prev, { role: "user", text: q }]);

    const deep = chips.has("深度思考");
    let streamed = "";
    let gotDelta = false;

    try {
      let id = activeConv;
      if (!id) {
        const created = await createConversation(q);
        id = created.id;
        setActiveConv(id);
        setConvTitle(created.title);
        setConversations((prev) => [created, ...prev]);
      }

      const finish = (res: MessageResult) => {
        setMessages((prev) => [...prev, res.message]);
        setConvTitle(res.conversation.title);
        setConversations((prev) =>
          prev.map((c) =>
            c.id === id
              ? {
                  ...c,
                  title: res.conversation.title,
                  source_count: res.conversation.source_count,
                  updated_at: res.conversation.updated_at,
                }
              : c
          )
        );
        setActiveMsg(null);
        if (res.message.sources?.[0]) setActiveCite(res.message.sources[0].id);
      };

      let res: MessageResult | null = null;
      try {
        res = await streamMessage(id, q, deep, {
          onStage: (text) => setStage(text + "…"),
          onSources: (sources) => {
            if (sources[0]) setActiveCite(sources[0].id);
          },
          onDelta: (text) => {
            gotDelta = true;
            streamed += text;
            setStreamBuf(streamed);
          },
          onReset: () => {
            streamed = "";
            setStreamBuf("");
          },
        }, anchor);
      } catch (streamErr) {
        // SSE 被中间层缓冲/连接中断时退化为整段请求，用户仍能拿到答案
        if (gotDelta) throw streamErr;
        setStage("已切换为普通模式…");
        res = await postMessage(id, q, deep, anchor);
      }
      finish(res);
    } catch (e) {
      fail(e);
      // 发送失败：撤回乐观插入的用户消息，避免出现未落盘的假消息
      setMessages((prev) => prev.filter((m, i) => i !== prev.length - 1 || m.text !== q));
    } finally {
      setThinking(false);
      setStreamBuf("");
      setStage("");
    }
  };

  const newChat = () => {
    setActiveConv("");
    setConvTitle("新对话");
    setMessages([]);
    setActiveCite(null);
    setActiveMsg(null);
    setFeedback({});
    setRegenAt(null);
    setErr("");
  };

  /** 真·重新生成：按该条回答对应的提问重跑，原地覆盖（P0-1） */
  const regenerate = async (index: number) => {
    const target = messages[index];
    if (!target || target.role !== "assistant") return;
    if (!activeConv || !target.id) {
      notify("该回答缺少消息 ID，无法重新生成");
      return;
    }
    if (regenAt !== null || thinking) return;
    setErr("");
    setRegenAt(index);
    try {
      const res = await regenerateMessage(activeConv, target.id);
      setMessages((prev) => prev.map((m, i) => (i === index ? { ...res.message, id: target.id } : m)));
      setConvTitle(res.conversation.title);
      setConversations((prev) =>
        prev.map((c) =>
          c.id === activeConv
            ? { ...c, title: res.conversation.title, source_count: res.conversation.source_count, updated_at: res.conversation.updated_at }
            : c
        )
      );
      // 重新生成后原反馈作废
      setFeedback((prev) => {
        const next = { ...prev };
        delete next[index];
        return next;
      });
      notify("已重新生成");
    } catch (e) {
      fail(e);
    } finally {
      setRegenAt(null);
    }
  };

  /** 有用 / 没用落库，再点一次取消（P0-2） */
  const vote = async (index: number, value: "up" | "down") => {
    const target = messages[index];
    if (!target?.id) {
      // 没有后端 id（历史数据异常）时退化为本地态，不谎称已保存
      setFeedback((prev) => ({ ...prev, [index]: value }));
      return;
    }
    const current = feedback[index];
    const next: "" | "up" | "down" = current === value ? "" : value;
    const snapshot = current;
    setFeedback((prev) => {
      const copy = { ...prev };
      if (next) copy[index] = next;
      else delete copy[index];
      return copy;
    });
    try {
      await patchFeedback(target.id, next);
      notify(next === "up" ? "已记录：有用" : next === "down" ? "已记录：没用" : "已取消反馈");
    } catch (e) {
      // 失败回滚，避免显示成已保存
      setFeedback((prev) => {
        const copy = { ...prev };
        if (snapshot) copy[index] = snapshot;
        else delete copy[index];
        return copy;
      });
      fail(e);
    }
  };

  const removeConv = async (id: string) => {
    setErr("");
    try {
      await deleteConversation(id);
      setConversations((prev) => prev.filter((c) => c.id !== id));
      if (activeConv === id) newChat();
    } catch (e) {
      fail(e);
    }
  };

  /* ---------- 会话管理：置顶 / 重命名 / 归档（P0-6） ---------- */
  const togglePin = async (c: Conversation) => {
    setErr("");
    try {
      await patchConversation(c.id, { pinned: !c.pinned });
      setConversations((prev) =>
        [...prev.map((x) => (x.id === c.id ? { ...x, pinned: !c.pinned } : x))].sort(
          (a, b) => Number(b.pinned ?? false) - Number(a.pinned ?? false) || b.updated_at.localeCompare(a.updated_at)
        )
      );
    } catch (e) {
      fail(e);
    }
  };

  const commitRename = async (c: Conversation) => {
    const title = renameText.trim();
    setRenaming(null);
    if (!title || title === c.title) return;
    setErr("");
    try {
      await patchConversation(c.id, { title });
      setConversations((prev) => prev.map((x) => (x.id === c.id ? { ...x, title } : x)));
      if (activeConv === c.id) setConvTitle(title);
    } catch (e) {
      fail(e);
    }
  };

  const toggleArchive = async (c: Conversation) => {
    setErr("");
    try {
      await patchConversation(c.id, { archived: !c.archived });
      setConversations((prev) => prev.filter((x) => x.id !== c.id));
      if (activeConv === c.id) newChat();
    } catch (e) {
      fail(e);
    }
  };

  /** 归档列表 ↔ 普通列表切换 */
  const switchList = (toArchived: boolean) => {
    setShowArchived(toArchived);
    setLoadingList(true);
    listConversations(toArchived)
      .then((list) => setConversations(toArchived ? list.filter((c) => c.archived) : list.filter((c) => !c.archived)))
      .catch(fail)
      .finally(() => setLoadingList(false));
  };

  const toggleMeta = (i: number) =>
    setOpenMeta((prev) => {
      const next = new Set(prev);
      next.has(i) ? next.delete(i) : next.add(i);
      return next;
    });

  const toggleChip = (c: string) =>
    setChips((prev) => {
      const next = new Set(prev);
      next.has(c) ? next.delete(c) : next.add(c);
      return next;
    });

  const groups = useMemo(() => {
    const order: string[] = [];
    const map: Record<string, Conversation[]> = {};
    for (const c of conversations) {
      const g = c.group || "更早";
      if (!map[g]) {
        map[g] = [];
        order.push(g);
      }
      map[g].push(c);
    }
    return order.map((g) => ({ g, items: map[g] }));
  }, [conversations]);

  const timeText = (c: Conversation) => {
    const t = c.updated_at || "";
    if (c.group === "今天") return t.slice(11, 16) || "刚刚";
    if (c.group === "昨天") return "昨天";
    return t.slice(5, 10) || "更早";
  };

  return (
    <>
      <TopBar active="chat" />
      {err && <div className="chatErr" role="alert">{err}</div>}
      {toast && (
        <div
          style={{
            position: "fixed",
            left: "50%",
            bottom: 90,
            transform: "translateX(-50%)",
            zIndex: 60,
            background: "rgba(30,30,30,.9)",
            color: "#fff",
            fontSize: 12,
            padding: "8px 16px",
            borderRadius: 20,
          }}
        >
          {toast}
        </div>
      )}
      <div className="shell">
        <ConvSidebar
          conversations={conversations}
          groups={groups}
          activeConv={activeConv}
          user={user}
          loadingList={loadingList}
          convFilter={convFilter}
          setConvFilter={setConvFilter}
          showArchived={showArchived}
          renaming={renaming}
          renameText={renameText}
          setRenaming={setRenaming}
          setRenameText={setRenameText}
          newChat={newChat}
          loadConv={loadConv}
          removeConv={removeConv}
          togglePin={togglePin}
          toggleArchive={toggleArchive}
          commitRename={commitRename}
          switchList={switchList}
        />

        {/* 中间：消息流 + 输入框 */}
        <main className="center">
          <div className="chead">
            <div className="ctitle">{convTitle}</div>
            {sources.length > 0 && <div className="mini">{sources.length} 条来源</div>}
            <div className="cacts" style={{ position: "relative" }}>
              <div
                className="act"
                title="分享对话"
                role="button"
                tabIndex={0}
                onClick={shareConv}
                onKeyDown={(e) => {
                  if (e.key === "Enter") shareConv();
                }}
                style={{ cursor: activeConv ? "pointer" : "not-allowed", opacity: activeConv ? 1 : 0.4 }}
              >
                <Icon name="share" className="i" />
              </div>
              <div
                className="act"
                title="更多"
                role="button"
                tabIndex={0}
                onClick={() => setMoreOpen((v) => !v)}
                onKeyDown={(e) => {
                  if (e.key === "Enter") setMoreOpen((v) => !v);
                }}
                style={{ cursor: "pointer" }}
              >
                <Icon name="more" className="i" />
              </div>
              {moreOpen && (
                <>
                  <div
                    style={{ position: "fixed", inset: 0, zIndex: 30 }}
                    onClick={() => setMoreOpen(false)}
                  />
                  <div
                    style={{
                      position: "absolute",
                      right: 0,
                      top: 34,
                      zIndex: 31,
                      minWidth: 172,
                      background: "var(--bg, #fff)",
                      border: "1px solid var(--bd, #eee)",
                      borderRadius: 10,
                      boxShadow: "0 10px 28px rgba(0,0,0,.12)",
                      padding: 6,
                      fontSize: 12,
                    }}
                  >
                    {[
                      { t: "复制对话链接", fn: () => { setMoreOpen(false); shareConv(); }, off: !activeConv },
                      { t: "导出为文本", fn: downloadConv, off: messages.length === 0 },
                      {
                        t: "复制最新回答",
                        fn: () => {
                          setMoreOpen(false);
                          if (lastAssistant) copyText(lastAssistant.text);
                        },
                        off: !lastAssistant,
                      },
                      {
                        t: "重新生成最后一条回答",
                        fn: () => {
                          setMoreOpen(false);
                          const idx = messages.map((m) => m.role).lastIndexOf("assistant");
                          if (idx >= 0) regenerate(idx);
                        },
                        off: !lastAssistant || regenAt !== null,
                      },
                      { t: "新建对话", fn: () => { setMoreOpen(false); newChat(); }, off: false },
                    ].map((item) => (
                      <div
                        key={item.t}
                        onClick={item.off ? undefined : item.fn}
                        style={{
                          padding: "8px 10px",
                          borderRadius: 7,
                          cursor: item.off ? "not-allowed" : "pointer",
                          color: item.off ? "var(--tx3)" : "var(--tx)",
                          opacity: item.off ? 0.5 : 1,
                        }}
                        onMouseEnter={(e) => {
                          if (!item.off) e.currentTarget.style.background = "var(--bg2, #faf8f5)";
                        }}
                        onMouseLeave={(e) => {
                          e.currentTarget.style.background = "transparent";
                        }}
                      >
                        {item.t}
                      </div>
                    ))}
                  </div>
                </>
              )}
            </div>
          </div>

          <div className="msgs" ref={msgsRef}>
            <div className="thread">
              {loadingMsgs && (
                <div style={{ textAlign: "center", color: "var(--tx3)", fontSize: 12, paddingTop: 70 }}>
                  正在读取历史对话…
                </div>
              )}
              {!loadingMsgs && messages.length === 0 && (
                <div
                  style={{
                    textAlign: "center",
                    color: "var(--tx3)",
                    fontSize: 12,
                    paddingTop: 70,
                    lineHeight: 1.8,
                  }}
                >
                  开始一个新对话，向校园智能助手提问吧。
                  <br />
                  例如：奖学金怎么申请？转专业需要什么条件？
                </div>
              )}
              {messages.map((m, i) =>
                m.role === "user" ? (
                  <div className="u" key={i}>
                    <div className="ub">{m.text}</div>
                  </div>
                ) : (
                  <AssistantMessage
                    key={i}
                    m={m}
                    index={i}
                    highlighted={focusMsg === m && activeMsg === i}
                    activeCite={activeCite}
                    setActiveCite={setActiveCite}
                    openMeta={openMeta}
                    toggleMeta={toggleMeta}
                    feedback={feedback}
                    vote={vote}
                    regenAt={regenAt}
                    regenerate={regenerate}
                    copyText={copyText}
                    faq={faq}
                    setInput={setInput}
                    setActiveMsg={setActiveMsg}
                    thinking={thinking}
                  />
                )
              )}
              {thinking && <ThinkingBubble stage={stage} streamBuf={streamBuf} />}
            </div>
          </div>

          <div className="comp">
            <div className="cbox">
              <textarea
                value={input}
                onChange={(e) => setInput(e.target.value)}
                placeholder="继续追问，例如：那核心课程有哪些？"
                rows={1}
                onKeyDown={(e) => {
                  if (e.key === "Enter" && !e.shiftKey) {
                    e.preventDefault();
                    send();
                  }
                }}
                style={{
                  width: "100%",
                  border: "none",
                  outline: "none",
                  resize: "none",
                  font: "inherit",
                  fontSize: 12.5,
                  color: "var(--tx)",
                  background: "transparent",
                  minHeight: 22,
                  maxHeight: 140,
                  paddingBottom: 9,
                }}
              />
              {showVoice && (
                <VoiceInput
                  compact
                  onTranscript={(t) => {
                    setInput((prev) => (prev ? `${prev}${t}` : t));
                    setShowVoice(false);
                  }}
                />
              )}
              <div className="cbar">
                <AttachButton compact onUploaded={() => setErr("")} />
                <span
                  className={`chip ${showVoice ? "on" : ""}`}
                  onClick={() => setShowVoice((v) => !v)}
                >
                  <Icon name="mic" className="i" />语音
                </span>
                <span
                  className={`chip ${chips.has("深度思考") ? "on" : ""}`}
                  onClick={() => toggleChip("深度思考")}
                >
                  深度思考
                </span>
                <button
                  className="send"
                  onClick={send}
                  disabled={!input.trim() || thinking}
                  aria-label="发送"
                >
                  <Icon name="send" className="i" />
                </button>
              </div>
            </div>
            <div className="cfoottext">
              回答由 AI 生成，请以原文为准；引用编号可点击查看来源。
            </div>
          </div>
        </main>

        <EvidencePanel
          sources={sources}
          activeCite={activeCite}
          setActiveCite={setActiveCite}
          selecting={activeMsg !== null}
        />
      </div>
    </>
  );
}
