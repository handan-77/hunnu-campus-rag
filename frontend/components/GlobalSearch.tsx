"use client";

import { useEffect, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import { Icon } from "./icons";
import { globalSearch, type SearchResult } from "@/lib/api";

/** TopBar 全局搜索：文档 / 对话 / 功能入口三组结果，点击跳转（P1-3）。 */
export function GlobalSearch() {
  const router = useRouter();
  const [open, setOpen] = useState(false);
  const [q, setQ] = useState("");
  const [result, setResult] = useState<SearchResult | null>(null);
  const [loading, setLoading] = useState(false);
  const boxRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const onDoc = (e: MouseEvent) => {
      if (boxRef.current && !boxRef.current.contains(e.target as Node)) setOpen(false);
    };
    document.addEventListener("mousedown", onDoc);
    return () => document.removeEventListener("mousedown", onDoc);
  }, []);

  useEffect(() => {
    if (!open) return;
    const t = setTimeout(() => {
      if (!q.trim()) {
        setResult(null);
        return;
      }
      setLoading(true);
      globalSearch(q.trim())
        .then(setResult)
        .catch(() => setResult(null))
        .finally(() => setLoading(false));
    }, 250);
    return () => clearTimeout(t);
  }, [q, open]);

  const go = (href: string) => {
    setOpen(false);
    setQ("");
    setResult(null);
    router.push(href);
  };

  const empty =
    result &&
    result.conversations.length === 0 &&
    result.docs.length === 0 &&
    result.actions.length === 0;

  return (
    <div ref={boxRef} style={{ position: "relative" }}>
      <div className="tsearch" style={{ cursor: "pointer" }} onClick={() => setOpen(true)}>
        <Icon name="search" className="i" />
        搜索文档、对话或功能
      </div>
      {open && (
        <div
          style={{
            position: "absolute",
            right: 0,
            top: 40,
            width: 380,
            maxHeight: 440,
            overflowY: "auto",
            background: "var(--card, #fff)",
            border: "1px solid var(--line, #e5e0da)",
            borderRadius: 12,
            boxShadow: "0 12px 40px rgba(0,0,0,.14)",
            zIndex: 80,
          }}
        >
          <div style={{ padding: "10px 12px", position: "sticky", top: 0, background: "var(--card, #fff)" }}>
            <input
              autoFocus
              value={q}
              onChange={(e) => setQ(e.target.value)}
              placeholder="输入关键词，如：奖学金、报修、转专业"
              style={{
                width: "100%",
                boxSizing: "border-box",
                border: "1px solid var(--line, #ddd)",
                borderRadius: 8,
                padding: "7px 10px",
                fontSize: 12,
                outline: "none",
              }}
            />
          </div>
          {loading && (
            <div style={{ padding: 16, textAlign: "center", fontSize: 11, color: "var(--tx3)" }}>搜索中…</div>
          )}
          {!loading && result && (
            <>
              {result.conversations.length > 0 && (
                <>
                  <div style={{ fontSize: 10, color: "var(--tx3)", padding: "6px 14px 2px" }}>历史对话</div>
                  {result.conversations.map((c) => (
                    <div
                      key={c.id}
                      onClick={() => go(`/chat?c=${encodeURIComponent(c.id)}`)}
                      style={{ padding: "8px 14px", cursor: "pointer", fontSize: 12 }}
                      className="gsrow"
                    >
                      <b>{c.title}</b>
                      <div style={{ fontSize: 10.5, color: "var(--tx3)", marginTop: 2 }}>{c.snippet}</div>
                    </div>
                  ))}
                </>
              )}
              {result.docs.length > 0 && (
                <>
                  <div style={{ fontSize: 10, color: "var(--tx3)", padding: "6px 14px 2px" }}>服务 / 文档</div>
                  {result.docs.map((d) => (
                    <div
                      key={d.slug}
                      onClick={() => go(`/services/${d.slug}`)}
                      style={{ padding: "8px 14px", cursor: "pointer", fontSize: 12 }}
                    >
                      <b>{d.title}</b>
                      <div style={{ fontSize: 10.5, color: "var(--tx3)", marginTop: 2 }}>{d.snippet}</div>
                    </div>
                  ))}
                </>
              )}
              {result.actions.length > 0 && (
                <>
                  <div style={{ fontSize: 10, color: "var(--tx3)", padding: "6px 14px 2px" }}>功能入口</div>
                  {result.actions.map((a) => (
                    <div
                      key={a.href}
                      onClick={() => go(a.href)}
                      style={{ padding: "8px 14px", cursor: "pointer", fontSize: 12 }}
                    >
                      {a.label} →
                    </div>
                  ))}
                </>
              )}
              {empty && (
                <div style={{ padding: 24, textAlign: "center", fontSize: 11, color: "var(--tx3)" }}>
                  没有匹配的对话、文档或功能
                </div>
              )}
            </>
          )}
        </div>
      )}
    </div>
  );
}
