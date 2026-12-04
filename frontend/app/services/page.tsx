"use client";

import { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { TopBar } from "@/components/TopBar";
import { Icon, type IconName } from "@/components/icons";
import {
  listServices,
  listTickets,
  ticketAction,
  type ServiceSummary,
  type Ticket,
} from "@/lib/api";

type Svc = { slug: string; title: string; summary: string; icon: IconName };

const ICONS: Record<string, IconName> = {
  timetable: "cal",
  grades: "score",
  exams: "exam",
  library: "book",
  campuscard: "card",
  repair: "wrench",
  express: "box",
  meeting: "room",
};

const STATUS_CLS: Record<string, string> = {
  待处理: "tag warn",
  处理中: "tag info",
  已完成: "tag ok",
  已取消: "tag",
};

/** 校园服务索引：8 个服务各自独立路由页面；工单走后端真实状态机（P0-5 / P1-2）。 */
export default function ServicesPage() {
  const [services, setServices] = useState<Svc[]>([]);
  const [tickets, setTickets] = useState<Ticket[]>([]);
  const [msg, setMsg] = useState("");

  const load = useCallback(() => {
    listServices()
      .then((list) =>
        setServices(list.map((s) => ({ ...s, icon: ICONS[s.slug] ?? "doc" })))
      )
      .catch(() => {});
    listTickets()
      .then(setTickets)
      .catch(() => {});
  }, []);

  useEffect(load, [load]);

  const act = async (t: Ticket, action: "progress" | "cancel" | "renew" | "rebook") => {
    setMsg("");
    try {
      const res = await ticketAction(t.id, action);
      setMsg(res.message);
      load();
    } catch (e) {
      setMsg(e instanceof Error ? e.message : "操作失败");
    }
  };

  const actionsFor = (t: Ticket) => {
    if (t.status === "待处理") return [{ a: "progress" as const, label: "查看进度" }];
    if (t.status === "处理中")
      return [
        { a: "progress" as const, label: "标记完成" },
        { a: "cancel" as const, label: "取消" },
      ];
    if (t.status === "已完成")
      return [{ a: "rebook" as const, label: t.type === "校园卡" ? "去补办" : "再次预约" }];
    return [];
  };

  return (
    <>
      <TopBar active="services" />
      <div className="shell">
        <main className="page">
          <div className="inner">
            <h1>校园服务</h1>
            <div className="sub">
              8 项常用服务，点击进入独立页面查询与办理；数据来自学校系统，结果以现场返回为准。
            </div>

            <div className="grid8">
              {services.map((s) => (
                <Link key={s.slug} href={`/services/${s.slug}`} className="svc">
                  <div className="ic">
                    <Icon name={s.icon} className="i" />
                  </div>
                  <div className="t">{s.title}</div>
                  <div className="d">{s.summary}</div>
                  <div className="st">
                    <i className="" />
                    进入服务 →
                  </div>
                </Link>
              ))}
              {services.length === 0 &&
                ["timetable", "grades", "exams", "library", "campuscard", "repair", "express", "meeting"].map(
                  (slug, i) => (
                    <Link key={slug} href={`/services/${slug}`} className="svc">
                      <div className="ic">
                        <Icon name={ICONS[slug]} className="i" />
                      </div>
                      <div className="t">{["课表查询", "成绩查询", "考试安排", "图书馆", "校园卡", "报修服务", "快递代收", "会议室预约"][i]}</div>
                      <div className="st">进入服务 →</div>
                    </Link>
                  )
                )}
            </div>

            <div className="tbl svctbl">
              <div className="thead">
                <div className="t">我的工单</div>
                <span style={{ fontSize: 10, color: "var(--tx3)" }}>
                  状态机：待处理 → 处理中 → 已完成 / 已取消
                </span>
              </div>
              <table>
                <thead>
                  <tr>
                    <th style={{ width: "32%" }}>事项</th>
                    <th>类型</th>
                    <th>提交时间</th>
                    <th>状态</th>
                    <th style={{ textAlign: "right" }}>操作</th>
                  </tr>
                </thead>
                <tbody>
                  {tickets.map((t) => (
                    <tr key={t.id}>
                      <td>
                        <b>{t.name}</b>
                      </td>
                      <td>{t.type || t.service_slug}</td>
                      <td>{t.created_at}</td>
                      <td>
                        <span className={STATUS_CLS[t.status] ?? "tag"}>{t.status}</span>
                      </td>
                      <td style={{ textAlign: "right" }}>
                        {actionsFor(t).map((a) => (
                          <a
                            key={a.a}
                            style={{ cursor: "pointer", marginLeft: 8 }}
                            onClick={() => act(t, a.a)}
                          >
                            {a.label}
                          </a>
                        ))}
                      </td>
                    </tr>
                  ))}
                  {tickets.length === 0 && (
                    <tr>
                      <td colSpan={5} style={{ textAlign: "center", color: "var(--tx3)", fontSize: 11 }}>
                        暂无工单；在「报修服务 / 校园卡 / 会议室预约」页提交后会出现在这里。
                      </td>
                    </tr>
                  )}
                </tbody>
              </table>
            </div>
            {msg && (
              <div style={{ fontSize: 11, color: "var(--red)", marginTop: 8 }} role="status">
                {msg}
              </div>
            )}
          </div>
        </main>
      </div>
      <div className="status">
        <span>8 项服务 · 数据实时返回（mock 数据源）</span>
        <span className="sp">
          <i className="dotg" />
          服务正常
        </span>
      </div>
    </>
  );
}
