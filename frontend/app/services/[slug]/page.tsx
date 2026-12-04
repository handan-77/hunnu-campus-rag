"use client";

import { Suspense, useCallback, useEffect, useState } from "react";
import { useParams } from "next/navigation";
import Link from "next/link";
import { TopBar } from "@/components/TopBar";
import {
  createTicket,
  getService,
  listTickets,
  ticketAction,
  type ServiceDetail,
  type Ticket,
} from "@/lib/api";

/** 8 个校园服务独立页面：/services/[slug]（P0-5 / P1-1）。
 *  数据来自 /api/services/{slug}；办理按钮走真实工单接口。 */
export default function ServicePage() {
  return (
    <Suspense fallback={null}>
      <ServiceInner />
    </Suspense>
  );
}

function ServiceInner() {
  const sp = useParams<{ slug: string }>();
  const slug = sp?.slug ?? "";
  const [data, setData] = useState<ServiceDetail | null>(null);
  const [tickets, setTickets] = useState<Ticket[]>([]);
  const [msg, setMsg] = useState("");
  const [err, setErr] = useState("");
  const [formOpen, setFormOpen] = useState(false);
  const [formName, setFormName] = useState("");
  const [formDetail, setFormDetail] = useState("");

  const loadTickets = useCallback(() => {
    listTickets().then(setTickets).catch(() => {});
  }, []);

  useEffect(() => {
    if (!slug) return;
    getService(slug)
      .then(setData)
      .catch((e) => setErr(e instanceof Error ? e.message : "加载失败"));
    loadTickets();
  }, [slug, loadTickets]);

  const act = async (t: Ticket, action: "progress" | "cancel" | "renew" | "rebook") => {
    setMsg("");
    try {
      const res = await ticketAction(t.id, action);
      setMsg(res.message);
      loadTickets();
    } catch (e) {
      setMsg(e instanceof Error ? e.message : "操作失败");
    }
  };

  const submit = async () => {
    if (!formName.trim()) return;
    setMsg("");
    try {
      await createTicket({
        service_slug: slug,
        name: formName.trim(),
        type: data?.actions.find((a) => a.form)?.ticket_type ?? data?.title ?? "",
        detail: formDetail,
      });
      setMsg(`「${formName.trim()}」已提交，状态：待处理`);
      setFormOpen(false);
      setFormName("");
      setFormDetail("");
      loadTickets();
    } catch (e) {
      setMsg(e instanceof Error ? e.message : "提交失败");
    }
  };

  if (err) {
    return (
      <>
        <TopBar active="services" />
        <div className="shell">
          <main className="page">
            <div className="inner">
              <h1>服务不存在</h1>
              <div className="sub">{err}</div>
              <Link href="/services" className="btn" style={{ textDecoration: "none" }}>
                返回校园服务
              </Link>
            </div>
          </main>
        </div>
      </>
    );
  }

  const formAction = data?.actions.find((a) => a.form);
  const plainActions = data?.actions.filter((a) => !a.form) ?? [];

  return (
    <>
      <TopBar active="services" />
      <div className="shell">
        <main className="page">
          <div className="inner">
            <h1>{data?.title ?? "加载中…"}</h1>
            <div className="sub">{data?.summary ?? ""}</div>
            <Link href="/services" style={{ fontSize: 11, color: "var(--tx3)", textDecoration: "none" }}>
              ← 返回服务列表
            </Link>

            {data && (
              <div className="tbl svctbl" style={{ marginTop: 12 }}>
                <table>
                  <thead>
                    <tr>
                      {data.columns.map((c) => (
                        <th key={c}>{c}</th>
                      ))}
                      {plainActions.length > 0 && <th style={{ textAlign: "right" }}>操作</th>}
                    </tr>
                  </thead>
                  <tbody>
                    {data.rows.map((row, i) => (
                      <tr key={i}>
                        {row.map((cell, j) => (
                          <td key={j}>{cell}</td>
                        ))}
                        {plainActions.length > 0 && (
                          <td style={{ textAlign: "right" }}>
                            {plainActions.map((a) => (
                              <a
                                key={a.label}
                                style={{ cursor: "pointer", marginLeft: 8 }}
                                onClick={() =>
                                  a.ticket_name &&
                                  createTicket({
                                    service_slug: slug,
                                    name: `${a.ticket_name}（${row[0]}）`,
                                    type: a.ticket_type ?? data.title,
                                  })
                                    .then((t) => {
                                      setMsg(`「${t.name}」已提交，状态：待处理`);
                                      loadTickets();
                                    })
                                    .catch((e) =>
                                      setMsg(e instanceof Error ? e.message : "提交失败")
                                    )
                                }
                              >
                                {a.label}
                              </a>
                            ))}
                          </td>
                        )}
                      </tr>
                    ))}
                    {data.rows.length === 0 && (
                      <tr>
                        <td colSpan={data.columns.length + (plainActions.length ? 1 : 0)} style={{ textAlign: "center", color: "var(--tx3)", fontSize: 11 }}>
                          暂无数据记录
                        </td>
                      </tr>
                    )}
                  </tbody>
                </table>
                {data.gpa && (
                  <div style={{ padding: "10px 14px", fontSize: 12, fontWeight: 700 }}>{data.gpa}</div>
                )}
                <div style={{ padding: "8px 14px", fontSize: 11, color: "var(--tx3)", lineHeight: 1.8 }}>
                  {data.notes.map((n, i) => (
                    <div key={i}>· {n}</div>
                  ))}
                </div>
              </div>
            )}

            {formAction && (
              <div style={{ marginTop: 16 }}>
                {!formOpen ? (
                  <button className="btn" onClick={() => setFormOpen(true)}>
                    {formAction.label}
                  </button>
                ) : (
                  <div
                    style={{
                      border: "1px solid var(--line, #e5e0da)",
                      borderRadius: 12,
                      padding: 14,
                      display: "flex",
                      flexDirection: "column",
                      gap: 8,
                      maxWidth: 520,
                    }}
                  >
                    <input
                      value={formName}
                      onChange={(e) => setFormName(e.target.value)}
                      placeholder={`${formAction.ticket_name}事由，如：宿舍 6 栋 412 空调不制冷`}
                      style={{
                        border: "1px solid var(--line, #ddd)",
                        borderRadius: 8,
                        padding: "8px 10px",
                        fontSize: 12,
                        outline: "none",
                      }}
                    />
                    <textarea
                      value={formDetail}
                      onChange={(e) => setFormDetail(e.target.value)}
                      placeholder="补充说明（可选）：故障现象、期望上门时间等"
                      rows={3}
                      style={{
                        border: "1px solid var(--line, #ddd)",
                        borderRadius: 8,
                        padding: "8px 10px",
                        fontSize: 12,
                        outline: "none",
                        resize: "vertical",
                      }}
                    />
                    <div style={{ display: "flex", gap: 8 }}>
                      <button className="send" style={{ width: "auto", padding: "7px 18px" }} onClick={submit}>
                        提交
                      </button>
                      <button
                        className="chip"
                        onClick={() => setFormOpen(false)}
                        style={{ cursor: "pointer" }}
                      >
                        取消
                      </button>
                    </div>
                  </div>
                )}
              </div>
            )}

            {msg && (
              <div style={{ fontSize: 11, color: "var(--red)", marginTop: 10 }} role="status">
                {msg}
              </div>
            )}

            <div className="tbl svctbl" style={{ marginTop: 20 }}>
              <div className="thead">
                <div className="t">本服务相关工单</div>
              </div>
              <table>
                <thead>
                  <tr>
                    <th>事项</th>
                    <th>状态</th>
                    <th>提交时间</th>
                    <th style={{ textAlign: "right" }}>操作</th>
                  </tr>
                </thead>
                <tbody>
                  {tickets
                    .filter((t) => t.service_slug === slug)
                    .map((t) => (
                      <tr key={t.id}>
                        <td>
                          <b>{t.name}</b>
                        </td>
                        <td>
                          <span className="tag info">{t.status}</span>
                        </td>
                        <td>{t.created_at}</td>
                        <td style={{ textAlign: "right" }}>
                          {t.status === "待处理" && (
                            <a style={{ cursor: "pointer" }} onClick={() => act(t, "progress")}>
                              查看进度
                            </a>
                          )}
                          {t.status === "处理中" && (
                            <a style={{ cursor: "pointer" }} onClick={() => act(t, "cancel")}>
                              取消
                            </a>
                          )}
                          {t.status === "已完成" && (
                            <a style={{ cursor: "pointer" }} onClick={() => act(t, "rebook")}>
                              再次预约
                            </a>
                          )}
                        </td>
                      </tr>
                    ))}
                  {tickets.filter((t) => t.service_slug === slug).length === 0 && (
                    <tr>
                      <td colSpan={4} style={{ textAlign: "center", color: "var(--tx3)", fontSize: 11 }}>
                        暂无相关工单
                      </td>
                    </tr>
                  )}
                </tbody>
              </table>
            </div>
          </div>
        </main>
      </div>
      <div className="status">
        <span>当前为演示数据（mock），接口契约已冻结，接学校系统后无缝切换</span>
        <span className="sp">
          <i className="dotg" />
          服务正常
        </span>
      </div>
    </>
  );
}
