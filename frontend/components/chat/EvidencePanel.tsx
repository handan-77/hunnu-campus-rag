"use client";

/** 右侧证据栏（纯展示）：当前聚焦回答的引用来源列表。 */
import type { Source } from "@/lib/mock";

export interface EvidencePanelProps {
  sources: Source[];
  activeCite: string | null;
  setActiveCite: (v: string | null) => void;
  /** 是否正选中某条历史回答（标题文案区分） */
  selecting: boolean;
}

export function EvidencePanel(p: EvidencePanelProps) {
  return (
    <aside className="ev">
      <div className="evh">
        <div className="t">{p.selecting ? "该条回答的来源" : "最近一条回答的来源"}</div>
        <div className="d">点任意回答可切换 · 分数为向量相似度，非相关概率</div>
      </div>
      <div className="evbody">
        {p.sources.length === 0 ? (
          <div
            style={{
              fontSize: 11,
              color: "var(--tx3)",
              textAlign: "center",
              padding: "36px 12px",
              lineHeight: 1.7,
            }}
          >
            本次回答暂无引用来源
            <br />
            可尝试开启「深度思考」或补充附件正文
          </div>
        ) : (
          p.sources.map((s) => (
            <div
              key={s.id}
              className={`sr ${p.activeCite === s.id ? "active" : ""}`}
              onClick={() => p.setActiveCite(s.id)}
            >
              <div className="r1">
                <div className="sid">{s.id}</div>
                <div className="tt">{s.title}</div>
                <div
                  className="score"
                  style={{ flexShrink: 0, whiteSpace: "nowrap" }}
                  title="BGE-M3 向量余弦相似度（0–1），不是相关概率；混合检索还会结合 BM25 与 RRF 排序"
                >
                  相似度 {(s.score ?? 0).toFixed(2)}
                </div>
              </div>
              <div className="src">{s.meta}</div>
              <div className="txt">{s.excerpt}</div>
              {s.source_url ? (
                <a className="lk" href={s.source_url} target="_blank" rel="noreferrer">
                  打开原文 →
                </a>
              ) : (
                <span className="lk">打开原文 →</span>
              )}
            </div>
          ))
        )}
      </div>
      <div className="evfoot">
        <i className="dotg" />
        引用校验：{p.sources.length} 条均可在原文定位
      </div>
    </aside>
  );
}
