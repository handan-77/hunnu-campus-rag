"use client";

import { useEffect, useRef, useState } from "react";
import { Icon } from "./icons";
import { listNotifications, readNotifications, type Notification } from "@/lib/api";

/** 右上角消息入口 → 通知中心面板：列表、未读红点、详情、全部已读（P0-7）。 */
export function NotificationCenter() {
  const [open, setOpen] = useState(false);
  const [items, setItems] = useState<Notification[]>([]);
  const [unread, setUnread] = useState(0);
  const [detail, setDetail] = useState<Notification | null>(null);
  const [loading, setLoading] = useState(false);
  const boxRef = useRef<HTMLDivElement>(null);

  const load = () => {
    setLoading(true);
    listNotifications()
      .then((d) => {
        setItems(d.items);
        setUnread(d.unread);
      })
      .catch(() => {})
      .finally(() => setLoading(false));
  };

  useEffect(() => {
    if (open) load();
  }, [open]);

  useEffect(() => {
    const onDoc = (e: MouseEvent) => {
      if (boxRef.current && !boxRef.current.contains(e.target as Node)) setOpen(false);
    };
    document.addEventListener("mousedown", onDoc);
    return () => document.removeEventListener("mousedown", onDoc);
  }, []);

  const markAll = async () => {
    try {
      await readNotifications();
      load();
    } catch {
      // 静默：未读标脏下轮刷新
    }
  };

  const openOne = async (n: Notification) => {
    setDetail(n);
    if (!n.read) {
      try {
        await readNotifications([n.id]);
        setItems((prev) => prev.map((x) => (x.id === n.id ? { ...x, read: true } : x)));
        setUnread((u) => Math.max(0, u - 1));
      } catch {
        // 忽略
      }
    }
  };

  return (
    <div className="tbellwrap" ref={boxRef} style={{ position: "relative" }}>
      <div
        className="tbell"
        title="通知"
        style={{ cursor: "pointer" }}
        onClick={() => setOpen((o) => !o)}
      >
        <Icon name="bell" className="i" />
        {unread > 0 && (
          <span
            style={{
              position: "absolute",
              top: -4,
              right: -4,
              background: "var(--red)",
              color: "#fff",
              fontSize: 9,
              minWidth: 14,
              height: 14,
              borderRadius: 7,
              display: "flex",
              alignItems: "center",
              justifyContent: "center",
              padding: "0 3px",
            }}
          >
            {unread > 9 ? "9+" : unread}
          </span>
        )}
      </div>

      {open && (
        <div
          style={{
            position: "absolute",
            right: 0,
            top: 40,
            width: 330,
            maxHeight: 420,
            overflowY: "auto",
            background: "var(--card, #fff)",
            border: "1px solid var(--line, #e5e0da)",
            borderRadius: 12,
            boxShadow: "0 12px 40px rgba(0,0,0,.14)",
            zIndex: 80,
          }}
        >
          <div
            style={{
              display: "flex",
              justifyContent: "space-between",
              alignItems: "center",
              padding: "10px 14px",
              borderBottom: "1px solid var(--line, #eee)",
              position: "sticky",
              top: 0,
              background: "var(--card, #fff)",
            }}
          >
            <b style={{ fontSize: 13 }}>通知中心{unread > 0 ? `（${unread} 未读）` : ""}</b>
            <a
              style={{ fontSize: 11, cursor: "pointer", color: "var(--red)" }}
              onClick={markAll}
            >
              全部已读
            </a>
          </div>
          {loading ? (
            <div style={{ padding: 24, textAlign: "center", fontSize: 11, color: "var(--tx3)" }}>
              正在加载…
            </div>
          ) : items.length === 0 ? (
            <div style={{ padding: 28, textAlign: "center", fontSize: 11, color: "var(--tx3)" }}>
              暂无通知
            </div>
          ) : (
            items.map((n) => (
              <div
                key={n.id}
                onClick={() => openOne(n)}
                style={{
                  padding: "10px 14px",
                  borderBottom: "1px solid var(--line, #f2ede8)",
                  cursor: "pointer",
                  display: "flex",
                  gap: 8,
                  alignItems: "flex-start",
                  background: n.read ? "transparent" : "rgba(158,27,27,.05)",
                }}
              >
                <i
                  className="dotg"
                  style={{ marginTop: 5, opacity: n.read ? 0.25 : 1, flexShrink: 0 }}
                />
                <div style={{ minWidth: 0 }}>
                  <div style={{ fontSize: 12, fontWeight: n.read ? 400 : 700 }}>{n.title}</div>
                  <div
                    style={{
                      fontSize: 11,
                      color: "var(--tx3)",
                      overflow: "hidden",
                      textOverflow: "ellipsis",
                      whiteSpace: "nowrap",
                      marginTop: 2,
                    }}
                  >
                    {n.body || "（点击查看详情）"}
                  </div>
                  <div style={{ fontSize: 10, color: "var(--tx3)", marginTop: 2 }}>{n.created_at}</div>
                </div>
              </div>
            ))
          )}
        </div>
      )}

      {detail && (
        <div
          onClick={() => setDetail(null)}
          style={{
            position: "fixed",
            inset: 0,
            background: "rgba(0,0,0,.35)",
            zIndex: 100,
            display: "flex",
            alignItems: "center",
            justifyContent: "center",
          }}
        >
          <div
            onClick={(e) => e.stopPropagation()}
            style={{
              width: 420,
              maxWidth: "92vw",
              background: "var(--card, #fff)",
              borderRadius: 14,
              padding: 20,
              boxShadow: "0 20px 60px rgba(0,0,0,.25)",
            }}
          >
            <div style={{ fontSize: 14, fontWeight: 700, marginBottom: 8 }}>{detail.title}</div>
            <div style={{ fontSize: 10, color: "var(--tx3)", marginBottom: 12 }}>{detail.created_at}</div>
            <div style={{ fontSize: 12.5, lineHeight: 1.8, whiteSpace: "pre-wrap" }}>
              {detail.body || "（无正文）"}
            </div>
            <button
              className="send"
              style={{ marginTop: 16, width: "100%" }}
              onClick={() => setDetail(null)}
            >
              知道了
            </button>
          </div>
        </div>
      )}
    </div>
  );
}
