"use client";

/** 助手回答气泡（纯展示）：思考过程、引用 chip、检索详情、FAQ 兜底、反馈/重生成。 */
import { BrandMark } from "@/components/BrandMark";
import { splitCites, type Message } from "@/lib/mock";
import type { FaqItem } from "@/lib/api";

export interface AssistantMessageProps {
  m: Message;
  index: number;
  /** 是否为右侧证据栏当前聚焦的那条回答 */
  highlighted: boolean;
  activeCite: string | null;
  setActiveCite: (v: string | null) => void;
  openMeta: Set<number>;
  toggleMeta: (i: number) => void;
  feedback: Record<number, "up" | "down">;
  vote: (index: number, value: "up" | "down") => void;
  regenAt: number | null;
  regenerate: (index: number) => void;
  copyText: (text: string) => void;
  faq: FaqItem[];
  setInput: (v: string) => void;
  setActiveMsg: (i: number) => void;
  thinking: boolean;
}

export function AssistantMessage(p: AssistantMessageProps) {
  const { m, index: i } = p;
  return (
    <div
      className="a"
      onClick={() => {
        if ((m.sources?.length ?? 0) > 0) p.setActiveMsg(i);
      }}
      style={{
        cursor: (m.sources?.length ?? 0) > 0 ? "pointer" : "default",
        background: p.highlighted ? "var(--bg2, #faf8f5)" : undefined,
        borderRadius: p.highlighted ? 10 : undefined,
      }}
    >
      <BrandMark variant="red" size={27} className="aav" />
      <div style={{ minWidth: 0, flex: 1 }}>
        {/* 深度思考：展示过程步骤（有则折叠展示，回看历史也可展开） */}
        {(m.thinking_steps?.length ?? 0) > 0 && (
          <div style={{ marginBottom: 6 }}>
            <span
              className="uact"
              style={{ cursor: "pointer", color: "var(--tx3)" }}
              onClick={(e) => {
                e.stopPropagation();
                p.toggleMeta(-(i + 1));
              }}
            >
              🧠 思考过程{p.openMeta.has(-(i + 1)) ? " ▲" : " ▼"}
            </span>
            {p.openMeta.has(-(i + 1)) && (
              <div
                style={{
                  marginTop: 4,
                  borderLeft: "2px solid var(--red)",
                  paddingLeft: 10,
                  fontSize: 11,
                  lineHeight: 1.9,
                  color: "var(--tx2, #666)",
                }}
              >
                {m.thinking_steps!.map((s, k) => (
                  <div key={k}>
                    <span style={{ color: "var(--red)" }}>{k + 1}.</span> {s}
                  </div>
                ))}
              </div>
            )}
          </div>
        )}
        <div className="abody">
          {splitCites(m.text).map((part, j) =>
            typeof part === "string" ? (
              <span key={j}>{part}</span>
            ) : (
              <span
                key={j}
                className="cite"
                onClick={() => p.setActiveCite(part.cite)}
                title={`来源 ${part.cite}`}
                style={
                  p.activeCite === part.cite
                    ? {
                        background: "var(--red)",
                        color: "#fff",
                        borderColor: "var(--red)",
                      }
                    : undefined
                }
              >
                {part.cite}
              </span>
            )
          )}
        </div>
        {m.meta && <div className="steps">{m.meta}</div>}
        {/* P2-1 拒答兜底：未采信来源时给可点的提问建议 + 导入入口 */}
        {(m.sources?.length ?? 0) === 0 &&
          /不足|没有找到|未能找到|无法|不能给出/.test(m.text) &&
          p.faq.length > 0 && (
            <div style={{ marginTop: 8, border: "1px solid var(--bd)", borderRadius: 8, padding: 10, background: "var(--bg2, #faf8f5)" }}>
              <div style={{ fontSize: 11, color: "var(--tx2)", marginBottom: 6 }}>
                没找到依据？可以试试这些问法，或导入自己的资料后再问：
              </div>
              <div style={{ display: "flex", flexWrap: "wrap", gap: 6 }}>
                {p.faq.filter((f) => f.kind === "guide").slice(0, 4).map((f) => (
                  <span
                    key={f.q}
                    className="chip"
                    role="button"
                    tabIndex={0}
                    onClick={() => p.setInput(f.q)}
                    onKeyDown={(e) => { if (e.key === "Enter") p.setInput(f.q); }}
                    style={{ cursor: "pointer" }}
                  >
                    {f.q}
                  </span>
                ))}
                <a href="/import" className="chip" style={{ textDecoration: "none" }}>
                  导入个人资料 →
                </a>
              </div>
            </div>
          )}
        {/* 检索来源详情标签：历史消息可回看该次检索内容（P1-5） */}
        {(m.sources?.length ?? 0) > 0 && (
          <div style={{ marginTop: 6 }}>
            <span
              className="uact"
              onClick={() => p.toggleMeta(i)}
              style={{ cursor: "pointer" }}
            >
              🔎 检索来源 / 检索详情{p.openMeta.has(i) ? " ▲" : " ▼"}
            </span>
            {p.openMeta.has(i) && (
              <div
                style={{
                  marginTop: 6,
                  border: "1px solid var(--line, #eee)",
                  borderRadius: 8,
                  padding: 8,
                  fontSize: 11,
                  lineHeight: 1.7,
                  background: "var(--bg2, #faf8f5)",
                }}
              >
                {m.retrieval_meta && (
                  <div style={{ color: "var(--tx3)", marginBottom: 4 }}>
                    检索于 {m.retrieval_meta.at} · 采信 {m.retrieval_meta.source_titles.length} 条 · 引用{" "}
                    {m.retrieval_meta.cite_count} 处{m.retrieval_meta.summary ? ` · ${m.retrieval_meta.summary}` : ""}
                  </div>
                )}
                {m.sources?.map((s) => (
                  <div key={s.id} style={{ marginBottom: 4 }}>
                    <b>{s.id}</b> {s.title}
                    <span style={{ color: "var(--tx3)" }}> · {s.excerpt.slice(0, 48)}…</span>
                  </div>
                ))}
              </div>
            )}
          </div>
        )}
        <div className="under" onClick={(e) => e.stopPropagation()}>
          <span
            className="uact"
            role="button"
            tabIndex={0}
            onClick={() => p.copyText(m.text)}
            onKeyDown={(e) => {
              if (e.key === "Enter") p.copyText(m.text);
            }}
            style={{ cursor: "pointer" }}
          >
            复制
          </span>
          <span
            className="uact"
            role="button"
            tabIndex={0}
            onClick={() => p.regenerate(i)}
            onKeyDown={(e) => {
              if (e.key === "Enter") p.regenerate(i);
            }}
            style={{
              cursor: p.regenAt === null && !p.thinking ? "pointer" : "wait",
              opacity: p.regenAt === null ? 1 : 0.5,
            }}
          >
            {p.regenAt === i ? "重新生成中…" : "重新生成"}
          </span>
          <span
            className={`uact ${p.feedback[i] === "up" ? "on" : ""}`}
            role="button"
            tabIndex={0}
            onClick={() => p.vote(i, "up")}
            style={{ cursor: "pointer", color: p.feedback[i] === "up" ? "var(--red)" : undefined }}
          >
            有用
          </span>
          <span
            className={`uact ${p.feedback[i] === "down" ? "on" : ""}`}
            role="button"
            tabIndex={0}
            onClick={() => p.vote(i, "down")}
            style={{ cursor: "pointer", color: p.feedback[i] === "down" ? "var(--red)" : undefined }}
          >
            没用
          </span>
        </div>
      </div>
    </div>
  );
}
