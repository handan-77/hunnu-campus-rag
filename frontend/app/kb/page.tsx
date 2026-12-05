"use client";

import { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { TopBar } from "@/components/TopBar";
import { Icon } from "@/components/icons";
import { getKbSources, getKbStats, listImportRecords, type ImportRecord, type KbSource, type KbStats } from "@/lib/api";

const TABS = ["全部", "正文已入库", "仅附件入口"] as const;
type Tab = (typeof TABS)[number];

const statusTag = (status: string) => {
  switch (status) {
    case "full_text":
      return { cls: "tag ok", text: "正文已入库" };
    case "metadata_only":
      return { cls: "tag warn", text: "仅附件入口" };
    case "parsing":
      return { cls: "tag warn", text: "解析中" };
    case "failed":
      return { cls: "tag mute", text: "解析失败 · 扫描件" };
    default:
      return { cls: "tag mute", text: "—" };
  }
};

export default function KbPage() {
  const [stats, setStats] = useState<KbStats | null>(null);
  const [personalRecords, setPersonalRecords] = useState<ImportRecord[]>([]);
  const [items, setItems] = useState<KbSource[]>([]);
  const [total, setTotal] = useState(0);
  const [tab, setTab] = useState<Tab>("全部");
  const [category, setCategory] = useState("");
  const [q, setQ] = useState("");
  const [page, setPage] = useState(1);
  const [loading, setLoading] = useState(true);
  const [err, setErr] = useState("");
  const size = 20;

  useEffect(() => {
    getKbStats()
      .then(setStats)
      .catch((e) => setErr(e instanceof Error ? e.message : "读取统计失败"));
    listImportRecords()
      .then(setPersonalRecords)
      .catch((e) => setErr(e instanceof Error ? e.message : "读取个人知识库失败"));
  }, []);

  const load = useCallback(() => {
    setLoading(true);
    const contentStatus =
      tab === "正文已入库" ? "full_text" : tab === "仅附件入口" ? "metadata_only" : undefined;
    // 后端 /api/kb/sources 只按 category/q/page/size 过滤，正文状态在前端按接口返回筛
    getKbSources({ category: category || undefined, q: q.trim() || undefined, page, size })
      .then((data) => {
        setItems(contentStatus ? data.items.filter((it) => it.content_status === contentStatus) : data.items);
        setTotal(data.total);
      })
      .catch((e) => setErr(e instanceof Error ? e.message : "读取文档列表失败"))
      .finally(() => setLoading(false));
  }, [category, q, page, tab]);

  useEffect(() => {
    const timer = setTimeout(load, 200);
    return () => clearTimeout(timer);
  }, [load]);

  const fullTextPct = stats && stats.chunk_total
    ? Math.round((stats.chunk_full_text / stats.chunk_total) * 100)
    : 0;

  return (
    <>
      <TopBar active="kb" />
      {err && <div className="chatErr" role="alert">{err}</div>}
      <div className="shell">
        <main className="page">
          <div className="inner">
            <div className="hd">
              <div>
                <h1>知识库</h1>
                <div className="sub">校园制度、专业方案与通知附件统一入库，按条款切片，可追溯版本。</div>
              </div>
              <div className="hdacts">
                <div className="sel">知识库版本 <b>{stats?.collection ?? "—"}</b> ▾</div>
                <Link href="/import" className="btn" style={{ textDecoration: "none" }}>
                  <Icon name="up" className="i" />上传文档
                </Link>
              </div>
            </div>

            <div className="stats">
              <div className="st">
                <div className="k">文档总数</div>
                <div className="v">{(stats?.source_total ?? 0).toLocaleString()}<em>份</em></div>
              </div>
              <div className="st">
                <div className="k">条款片段</div>
                <div className="v">{(stats?.chunk_total ?? 0).toLocaleString()}<em>条</em></div>
              </div>
              <div className="st">
                <div className="k">正文已入库</div>
                <div className="v">{fullTextPct}<em>%</em></div>
                <div className="bar"><i style={{ width: `${fullTextPct}%` }} /></div>
              </div>
              <div className="st">
                <div className="k">本周新增</div>
                <div className="v">—</div>
                <div className="bar"><i style={{ width: "0%" }} /></div>
              </div>
            </div>

            <section className="block" style={{ marginBottom: 16 }}>
              <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", gap: 12 }}>
                <div>
                  <div className="bh">我的个人知识库</div>
                  <div className="sub">仅你本人可见，与校园公共库隔离；新导入会显示在这里。</div>
                </div>
                <Link href="/import" className="op" style={{ textDecoration: "none", whiteSpace: "nowrap" }}>
                  管理导入 →
                </Link>
              </div>
              <div style={{ marginTop: 8, fontSize: 11, color: "var(--tx2)" }}>
                共 {personalRecords.length} 次导入 · {personalRecords.reduce((sum, record) => sum + record.chunks, 0)} 个片段
              </div>
              {personalRecords.length === 0 ? (
                <div className="empty">还没有个人导入内容，可从“上传文档”添加。</div>
              ) : (
                personalRecords.map((record) => (
                  <div
                    key={record.id}
                    style={{
                      display: "flex",
                      alignItems: "center",
                      justifyContent: "space-between",
                      gap: 12,
                      padding: "10px 0",
                      borderTop: "1px solid var(--bd2)",
                    }}
                  >
                    <div style={{ minWidth: 0 }}>
                      <div style={{ fontSize: 12, fontWeight: 600, overflowWrap: "anywhere" }}>{record.filename}</div>
                      <div className="sub">
                        {record.source_type === "clipboard" ? "剪贴板" : record.source_type} · {record.rows} 条原文 · {record.chunks} 个片段
                      </div>
                    </div>
                    <div style={{ flexShrink: 0, textAlign: "right", fontSize: 10, color: "var(--tx3)" }}>
                      <div>{record.created_at}</div>
                      <span className="tag ok">已入库</span>
                    </div>
                  </div>
                ))
              )}
            </section>

            <div className="filters">
              <div className="ftabs">
                {TABS.map((t) => (
                  <a key={t} className={tab === t ? "on" : ""} onClick={() => { setTab(t); setPage(1); }}>
                    {t}
                  </a>
                ))}
              </div>
              <select
                className="sel"
                style={{ height: 34 }}
                value={category}
                onChange={(e) => { setCategory(e.target.value); setPage(1); }}
              >
                <option value="">全部分类</option>
                {(stats?.categories ?? []).map((c) => (
                  <option key={c.category} value={c.category}>
                    {c.category}（{c.chunks}）
                  </option>
                ))}
              </select>
              <div className="sel" style={{ height: 34 }}>按分片数排序 ▾</div>
              <div className="field fsearch">
                <Icon name="search" className="i" />
                <input
                  value={q}
                  onChange={(e) => { setQ(e.target.value); setPage(1); }}
                  placeholder="搜索文档标题"
                />
              </div>
            </div>

            <div className="tbl">
              <table>
                <thead>
                  <tr>
                    <th style={{ width: "34%" }}>文档</th>
                    <th>分类</th>
                    <th>正文状态</th>
                    <th>条款</th>
                    <th>更新时间</th>
                    <th style={{ textAlign: "right" }}>操作</th>
                  </tr>
                </thead>
                <tbody>
                  {items.map((d, i) => {
                    const tag = statusTag(d.content_status);
                    return (
                      <tr key={`${d.title}-${i}`}>
                        <td>
                          <div className="fn">
                            <div className="fico"><Icon name="doc" className="i" /></div>
                            <div>
                              <b>{d.title}</b>
                              <span>{d.category}</span>
                            </div>
                          </div>
                        </td>
                        <td>{d.category}</td>
                        <td><span className={tag.cls}>{tag.text}</span></td>
                        <td>{d.chunks}</td>
                        <td>{d.updated_at || "—"}</td>
                        <td style={{ textAlign: "right" }}>
                          {d.source_url ? (
                            <a className="op" href={d.source_url} target="_blank" rel="noreferrer">打开原文</a>
                          ) : (
                            <span className="op mute">—</span>
                          )}
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
              {loading && <div className="empty">正在加载…</div>}
              {!loading && items.length === 0 && <div className="empty">没有匹配的文档，试试换个筛选条件。</div>}
            </div>

            {total > size && (
              <div className="pager">
                <button className="btn ghost" disabled={page <= 1} onClick={() => setPage((p) => p - 1)}>上一页</button>
                <span>{page} / {Math.ceil(total / size)}</span>
                <button className="btn ghost" disabled={page >= Math.ceil(total / size)} onClick={() => setPage((p) => p + 1)}>下一页</button>
              </div>
            )}
          </div>
        </main>
      </div>
      <div className="status">
        <span>{stats?.collection ?? "知识库"} · {stats?.chunk_total?.toLocaleString() ?? 0} 条片段</span>
        <span>正文 {stats?.chunk_full_text?.toLocaleString() ?? 0} · 附件入口 {stats?.chunk_metadata_only?.toLocaleString() ?? 0}</span>
        <span className="sp"><i className="dotg" />索引服务正常</span>
      </div>
    </>
  );
}
