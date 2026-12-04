"use client";

import { useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import Link from "next/link";
import { TopBar } from "@/components/TopBar";
import { Icon, type IconName } from "@/components/icons";
import { VoiceInput } from "@/components/VoiceInput";
import { AttachButton } from "@/components/AttachButton";
import {
  createConversation,
  getCachedUser,
  getKbStats,
  getMe,
  getToken,
  listConversations,
  listFaq,
  postMessage,
  type Conversation,
  type FaqItem,
  type User,
} from "@/lib/api";

const PHOTOS = [
  { src: "/img/campus1.jpg", cap: "岳麓山下 · 二里半", sub: "校园通知与制度文件已接入知识库" },
  { src: "/img/campus2.jpg", cap: "桃花坪 · 文学院", sub: "历史建筑与书香校园" },
  { src: "/img/campus3.jpg", cap: "二里半 · 樱花季", sub: "春天的校园大道" },
];

const QUICK: { t: string; d: string; icon: IconName }[] = [
  { t: "课表查询", d: "本周课程、调课通知", icon: "cal" },
  { t: "图书馆服务", d: "开放时间、借阅续借", icon: "book" },
  { t: "校卡服务", d: "挂失、补办、余额", icon: "card" },
  { t: "报修服务", d: "宿舍水电、网络故障", icon: "wrench" },
];

/** 按时段返回问候词（客户端取时间，避免 SSG 预渲染不稳定值） */
function greetingFromHour(h: number): string {
  if (h < 6) return "夜深了";
  if (h < 12) return "上午好";
  if (h < 14) return "中午好";
  if (h < 18) return "下午好";
  return "晚上好";
}

function convTime(c: Conversation): string {
  if (c.group === "今天") return c.updated_at.slice(11, 16) || "刚刚";
  if (c.group === "昨天") return "昨天";
  return c.updated_at.slice(5, 10) || "更早";
}

/** 首页：问候/片段数/最近对话接真接口；提问框建会话发消息后跳会话页。游客态只读浏览。 */
export default function HomePage() {
  const router = useRouter();
  const [slide, setSlide] = useState(0);
  const [chips, setChips] = useState<Set<string>>(new Set(["深度思考"]));
  const [query, setQuery] = useState("");
  const [user, setUser] = useState<User | null>(null);
  const [chunkTotal, setChunkTotal] = useState<number | null>(null);
  const [recent, setRecent] = useState<Conversation[]>([]);
  const [sending, setSending] = useState(false);
  const [err, setErr] = useState("");
  const [greeting, setGreeting] = useState("你好");
  const [showVoice, setShowVoice] = useState(false);
  const [faq, setFaq] = useState<FaqItem[]>([]);
  const [faqOpen, setFaqOpen] = useState<string>("");

  useEffect(() => {
    setGreeting(greetingFromHour(new Date().getHours()));
    if (!getToken()) return; // 游客：问候"同学你好"，片段数与最近对话显示占位，不触发 401 跳转
    setUser(getCachedUser());
    getMe().then(setUser).catch(() => {});
    getKbStats()
      .then((s) => setChunkTotal(s.chunk_total))
      .catch(() => {});
    listConversations()
      .then((list) => setRecent(list.slice(0, 3)))
      .catch(() => {});
    listFaq().then(setFaq).catch(() => {});
  }, []);

  const toggle = (c: string) =>
    setChips((prev) => {
      const next = new Set(prev);
      next.has(c) ? next.delete(c) : next.add(c);
      return next;
    });

  const prevSlide = () => setSlide((s) => (s - 1 + PHOTOS.length) % PHOTOS.length);
  const nextSlide = () => setSlide((s) => (s + 1) % PHOTOS.length);
  const photo = PHOTOS[slide];

  const ask = async () => {
    const q = query.trim();
    if (!q || sending) return;
    setErr("");
    setSending(true);
    try {
      // 与 chat 页发送逻辑一致：先建会话再发消息，成功后进入该会话
      const created = await createConversation(q);
      await postMessage(created.id, q, chips.has("深度思考"));
      router.push(`/chat?c=${encodeURIComponent(created.id)}`);
    } catch (e) {
      setErr(e instanceof Error ? e.message : "发送失败，请稍后重试");
      setSending(false);
    }
  };

  return (
    <>
      <TopBar active="home" />
      {err && (
        <div className="chatErr" role="alert">
          {err}
        </div>
      )}
      <div className="shell">
        <main className="page">
          <div className="inner">
            <div className="hero">
              <div>
                <h1>
                  {greeting}，{user?.name ?? "同学你好"}
                </h1>
                <div className="sub">
                  问政策、查办事，或者把微信 / QQ 聊天记录导入进来直接问。
                </div>
              </div>
              <Link href="/chat" className="btn lg" style={{ textDecoration: "none" }}>
                开始对话<Icon name="arrow" className="i" />
              </Link>
            </div>

            <div className="ask">
              <div className="ph">
                <input
                  value={query}
                  onChange={(e) => setQuery(e.target.value)}
                  placeholder="今天想了解什么？例如：转专业需要什么条件？"
                  onKeyDown={(e) => {
                    if (e.key === "Enter" && query.trim()) ask();
                  }}
                />
              </div>
              <div className="bar">
                <AttachButton onUploaded={() => {}} />
                <span className="chip" onClick={() => setShowVoice((v) => !v)}>
                  <Icon name="mic" className="i" />语音
                </span>
                <span className={`chip ${chips.has("深度思考") ? "on" : ""}`} onClick={() => toggle("深度思考")}>
                  深度思考
                </span>
                <button
                  className="send"
                  onClick={ask}
                  disabled={!query.trim() || sending}
                  aria-label="发送"
                >
                  <Icon name="send" className="i" />
                </button>
              </div>
              {showVoice && (
                <VoiceInput
                  onTranscript={(t) => {
                    setQuery((prev) => (prev ? `${prev}${t}` : t));
                    setShowVoice(false);
                  }}
                />
              )}
            </div>

            <div className="quick">
              {QUICK.map((q) => (
                <Link href="/chat" key={q.t} className="qc" style={{ textDecoration: "none", color: "inherit" }}>
                  <div className="tile">
                    <Icon name={q.icon} className="i" />
                  </div>
                  <div>
                    <div className="t">{q.t}</div>
                    <div className="d">{q.d}</div>
                  </div>
                </Link>
              ))}
            </div>

            {faq.length > 0 && (
              <div style={{ border: "1px solid var(--bd)", borderRadius: 14, padding: 14, margin: "14px 0" }}>
                <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", marginBottom: 8 }}>
                  <b style={{ fontSize: 13 }}>常见问题与提问建议</b>
                  <span style={{ fontSize: 11, color: "var(--tx3)" }}>
                    服务类为演示数据 · 制度类请让 AI 给引用
                  </span>
                </div>
                <div style={{ display: "flex", flexWrap: "wrap", gap: 6 }}>
                  {faq.map((f) => (
                    <span
                      key={f.q}
                      className="chip"
                      role="button"
                      tabIndex={0}
                      onClick={() => setFaqOpen(faqOpen === f.q ? "" : f.q)}
                      onKeyDown={(e) => { if (e.key === "Enter") setFaqOpen(faqOpen === f.q ? "" : f.q); }}
                      style={{ cursor: "pointer" }}
                    >
                      {f.q}
                    </span>
                  ))}
                </div>
                {faqOpen && (
                  <div style={{ marginTop: 10, fontSize: 12, color: "var(--tx2)", lineHeight: 1.7 }}>
                    <div>{faq.find((f) => f.q === faqOpen)?.a}</div>
                    <div style={{ display: "flex", gap: 8, marginTop: 6 }}>
                      <Link href={faq.find((f) => f.q === faqOpen)?.href ?? "/chat"} style={{ color: "var(--red)" }}>
                        前往对应页面 →
                      </Link>
                      <button
                        className="btn ghost"
                        style={{ padding: "2px 8px", fontSize: 11 }}
                        onClick={() => { setQuery(faqOpen); setFaqOpen(""); }}
                      >
                        用这句话提问
                      </button>
                    </div>
                  </div>
                )}
              </div>
            )}

            <div className="banner">
              <img className="photo" src={photo.src} alt="校园风光" />
              <div className="shade" />
              <div className="cap">
                <b>{photo.cap}</b>
                <span>{photo.sub}</span>
              </div>
              <div className="cnt">{slide + 1} / {PHOTOS.length}</div>
              <button className="navb l" onClick={prevSlide} aria-label="上一张">‹</button>
              <button className="navb r" onClick={nextSlide} aria-label="下一张">›</button>
              <div className="dots">
                {PHOTOS.map((_, i) => (
                  <i key={i} className={i === slide ? "on" : ""} onClick={() => setSlide(i)} />
                ))}
              </div>
            </div>

            <div className="recent">
              <div className="t">最近对话</div>
              <Link href="/chat" style={{ textDecoration: "none" }}>查看全部 →</Link>
            </div>
            {recent.length === 0 ? (
              <div className="empty">
                {user ? "暂无最近对话，开始第一次提问吧。" : "登录后可查看最近对话，也可直接在上方提问。"}
              </div>
            ) : (
              recent.map((c) => (
                <Link
                  key={c.id}
                  href={`/chat?c=${encodeURIComponent(c.id)}`}
                  className="ritem"
                  style={{ textDecoration: "none", color: "inherit" }}
                >
                  <div style={{ minWidth: 0 }}>
                    <div className="tt">{c.title}</div>
                    {/* 契约暂无摘要字段，按约定先用 title 顶上，不在前端编造摘要 */}
                    <div className="ss">{c.title}</div>
                  </div>
                  <div className="mt">
                    <div className="tm">{convTime(c)}</div>
                    <span className="tag info">{c.source_count} 条来源</span>
                  </div>
                </Link>
              ))
            )}
          </div>
        </main>
      </div>
      <div className="status">
        <span>
          知识库 {chunkTotal == null ? "—" : chunkTotal.toLocaleString()} 条片段
        </span>
        {/* 后端暂无"上次更新"口径，隐藏该行，不编造时间 */}
        <span className="sp">
          <i className="dotg" />
          服务正常
        </span>
      </div>
    </>
  );
}
