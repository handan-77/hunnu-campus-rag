"use client";

/** 会话侧栏（纯展示）：列表/搜索/置顶/重命名/归档/删除，逻辑由父组件回调。 */
import { Icon } from "@/components/icons";
import type { Conversation, User } from "@/lib/api";

export interface ConvSidebarProps {
  conversations: Conversation[];
  groups: { g: string; items: Conversation[] }[];
  activeConv: string;
  user: User | null;
  loadingList: boolean;
  convFilter: string;
  setConvFilter: (v: string) => void;
  showArchived: boolean;
  renaming: string | null;
  renameText: string;
  setRenaming: (v: string | null) => void;
  setRenameText: (v: string) => void;
  newChat: () => void;
  loadConv: (id: string) => void;
  removeConv: (id: string) => void;
  togglePin: (c: Conversation) => void;
  toggleArchive: (c: Conversation) => void;
  commitRename: (c: Conversation) => void;
  switchList: (toArchived: boolean) => void;
}

const timeText = (c: Conversation) => {
  const t = c.updated_at || "";
  if (c.group === "今天") return t.slice(11, 16) || "刚刚";
  if (c.group === "昨天") return "昨天";
  return t.slice(5, 10) || "更早";
};

export function ConvSidebar(p: ConvSidebarProps) {
  return (
    <aside className="sb">
      <div className="new" onClick={p.newChat}>
        <Icon name="plus" className="i" />新对话
      </div>
      <div className="sbs">
        <Icon name="search" className="i" />
        <input
          value={p.convFilter}
          onChange={(e) => p.setConvFilter(e.target.value)}
          placeholder="搜索会话"
          style={{
            border: "none",
            outline: "none",
            background: "transparent",
            font: "inherit",
            fontSize: 11,
            color: "var(--tx)",
            width: "100%",
          }}
        />
      </div>
      <div style={{ display: "flex", gap: 6, padding: "4px 10px", fontSize: 10.5 }}>
        <span
          onClick={() => p.switchList(false)}
          style={{
            cursor: "pointer",
            padding: "3px 8px",
            borderRadius: 6,
            background: !p.showArchived ? "var(--red)" : "transparent",
            color: !p.showArchived ? "#fff" : "var(--tx3)",
          }}
        >
          全部
        </span>
        <span
          onClick={() => p.switchList(true)}
          style={{
            cursor: "pointer",
            padding: "3px 8px",
            borderRadius: 6,
            background: p.showArchived ? "var(--red)" : "transparent",
            color: p.showArchived ? "#fff" : "var(--tx3)",
          }}
        >
          归档
        </span>
      </div>
      {p.loadingList ? (
        <div style={{ fontSize: 11, color: "var(--tx3)", padding: "12px 14px" }}>正在加载会话…</div>
      ) : (
        (() => {
          const kw = p.convFilter.trim().toLowerCase();
          const filtered = kw
            ? p.conversations.filter((c) => c.title.toLowerCase().includes(kw))
            : p.conversations;
          const pinned = !p.showArchived ? filtered.filter((c) => c.pinned) : [];
          const rest = filtered.filter((c) => !pinned.includes(c));
          const render = (c: Conversation) => (
            <div
              key={c.id}
              className={`sess ${p.activeConv === c.id ? "on" : ""}`}
              onClick={() => p.loadConv(c.id)}
            >
              {p.renaming === c.id ? (
                <input
                  autoFocus
                  value={p.renameText}
                  onChange={(e) => p.setRenameText(e.target.value)}
                  onClick={(e) => e.stopPropagation()}
                  onKeyDown={(e) => {
                    if (e.key === "Enter") p.commitRename(c);
                    if (e.key === "Escape") p.setRenaming(null);
                  }}
                  onBlur={() => p.commitRename(c)}
                  style={{
                    border: "1px solid var(--red)",
                    borderRadius: 6,
                    padding: "3px 6px",
                    fontSize: 11.5,
                    width: "100%",
                    outline: "none",
                  }}
                />
              ) : (
                <>
                  <div className="t">
                    {!p.showArchived && c.pinned && <span title="已置顶">📌 </span>}
                    {c.title}
                  </div>
                  <div className="m">
                    {timeText(c)} · {c.source_count} 条来源
                    <span style={{ display: "inline-flex", gap: 6, marginLeft: "auto" }}>
                      <span
                        className="del"
                        title={c.pinned ? "取消置顶" : "置顶"}
                        onClick={(e) => {
                          e.stopPropagation();
                          p.togglePin(c);
                        }}
                      >
                        📌
                      </span>
                      <span
                        className="del"
                        title="重命名"
                        onClick={(e) => {
                          e.stopPropagation();
                          p.setRenaming(c.id);
                          p.setRenameText(c.title);
                        }}
                      >
                        ✏️
                      </span>
                      <span
                        className="del"
                        title={p.showArchived ? "恢复" : "归档"}
                        onClick={(e) => {
                          e.stopPropagation();
                          p.toggleArchive(c);
                        }}
                      >
                        {p.showArchived ? "↩️" : "📦"}
                      </span>
                      <span
                        className="del"
                        title="删除会话"
                        onClick={(e) => {
                          e.stopPropagation();
                          p.removeConv(c.id);
                        }}
                      >
                        <Icon name="trash" className="i" />
                      </span>
                    </span>
                  </div>
                </>
              )}
            </div>
          );
          return (
            <>
              {pinned.length > 0 && (
                <div>
                  <div className="sec">置顶</div>
                  {pinned.map(render)}
                </div>
              )}
              {rest.length === 0 && pinned.length === 0 && (
                <div style={{ fontSize: 11, color: "var(--tx3)", padding: "12px 14px" }}>
                  {p.showArchived ? "暂无归档会话" : kw ? "没有匹配的会话" : "暂无会话，点上方「新对话」开始"}
                </div>
              )}
              {!p.showArchived &&
                p.groups
                  .map((grp) => ({ ...grp, items: grp.items.filter((c) => rest.includes(c)) }))
                  .filter((grp) => grp.items.length > 0)
                  .map((grp) => (
                    <div key={grp.g}>
                      <div className="sec">{grp.g}</div>
                      {grp.items.map(render)}
                    </div>
                  ))}
              {p.showArchived && (
                <div>
                  <div className="sec">已归档</div>
                  {rest.map(render)}
                </div>
              )}
            </>
          );
        })()
      )}
      <div className="me">
        <div className="av" style={{ overflow: "hidden", padding: 0 }}>
          {p.user?.avatar ? (
            // eslint-disable-next-line @next/next/no-img-element
            <img src={p.user.avatar} alt="头像" style={{ width: "100%", height: "100%", objectFit: "cover" }} />
          ) : (
            p.user?.avatar_text ?? "游"
          )}
        </div>
        <div>
          <div className="n">{p.user?.name ?? "游客"}</div>
          <div className="d">{p.user ? `${p.user.college} · ${p.user.grade}` : "登录后同步对话"}</div>
        </div>
      </div>
    </aside>
  );
}
