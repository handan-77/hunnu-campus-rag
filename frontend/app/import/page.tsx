"use client";

import { useEffect, useRef, useState } from "react";
import Link from "next/link";
import { TopBar } from "@/components/TopBar";
import { Icon, type IconName } from "@/components/icons";
import {
  commitImport,
  commitImportText,
  deleteImportRecord,
  getToken,
  listImportRecords,
  previewImport,
  type ImportCommit,
  type ImportPreview,
  type ImportRecord,
  type ImportSourceType,
} from "@/lib/api";

type SrcKey = "wechat" | "qq" | "file" | "clipboard";

const SOURCES: { key: SrcKey; t: string; d: string; icon: IconName }[] = [
  { key: "wechat", t: "微信聊天记录", d: "CSV", icon: "wechat" },
  { key: "qq", t: "QQ 聊天记录", d: "TXT", icon: "qq" },
  { key: "file", t: "文件", d: "CSV / TXT / Markdown", icon: "doc" },
  { key: "clipboard", t: "剪贴板粘贴", d: "直接粘贴文字", icon: "doc" },
];

const sourceTypeOf = (key: SrcKey): ImportSourceType =>
  key === "file" || key === "clipboard" ? "auto" : key;

const typeLabel = (t: string) =>
  ({ wechat: "微信", qq: "QQ", markdown: "Markdown", txt: "TXT", csv: "CSV", auto: "自动", clipboard: "粘贴文本" } as Record<string, string>)[t] ?? t;

export default function ImportPage() {
  const [src, setSrc] = useState<SrcKey>("wechat");
  const [fileObj, setFileObj] = useState<File | null>(null);
  const [preview, setPreview] = useState<ImportPreview | null>(null);
  const [records, setRecords] = useState<ImportRecord[]>([]);
  const [consent, setConsent] = useState(false);
  const [result, setResult] = useState<ImportCommit | null>(null);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const [over, setOver] = useState(false);
  const [clipText, setClipText] = useState("");
  const [clipTitle, setClipTitle] = useState("");
  const [clipMsg, setClipMsg] = useState("");
  const inputRef = useRef<HTMLInputElement>(null);

  const refreshRecords = () => {
    listImportRecords()
      .then(setRecords)
      .catch((e) => setErr(e instanceof Error ? e.message : "读取导入记录失败"));
  };

  useEffect(() => {
    if (!getToken()) {
      window.location.href = "/login";
      return;
    }
    refreshRecords();
  }, []);

  const pick = async (files: FileList | null) => {
    if (!files || files.length === 0) return;
    setErr("");
    setResult(null);
    setPreview(null);
    const f = files[0];
    if (f.type.startsWith("image/") || /\.(png|jpe?g|gif|bmp|webp)$/i.test(f.name)) {
      setErr(
        "暂不支持截图 OCR：图片无法直接解析出文字。请先把图片中的聊天文字复制出来（手机端可长按识图 / 电脑端手动复制），粘贴到「剪贴板粘贴」来源导入。"
      );
      return;
    }
    setFileObj(f);
    setBusy(true);
    try {
      setPreview(await previewImport(f, sourceTypeOf(src)));
    } catch (e) {
      setErr(e instanceof Error ? e.message : "预览失败");
    } finally {
      setBusy(false);
    }
  };

  const readClipboard = async () => {
    setClipMsg("");
    try {
      const text = await navigator.clipboard.readText();
      if (!text.trim()) {
        setClipMsg("剪贴板是空的");
        return;
      }
      setClipText(text);
      setClipMsg(`已读取 ${text.length.toLocaleString()} 个字符，可在下方检查/编辑后再导入`);
    } catch {
      setClipMsg("浏览器未授权读取剪贴板，请直接在文本框中手动粘贴（Ctrl+V）");
    }
  };

  const importClip = async () => {
    if (!clipText.trim()) {
      setClipMsg("请先粘贴文本内容");
      return;
    }
    setErr("");
    setClipMsg("正在切片并向量化…");
    try {
      const res = await commitImportText(clipText, clipTitle.trim() || "剪贴板文本");
      setClipMsg(
        res.duplicated
          ? `该内容已导入过，未重复入库（${res.rows} 条，${res.chunks} 个片段）。`
          : `导入完成：${res.rows} 条消息，切片 ${res.chunks} 条，可在对话页提问。`
      );
      refreshRecords();
    } catch (e) {
      setClipMsg("");
      setErr(e instanceof Error ? e.message : "导入失败");
    }
  };

  const start = async () => {
    if (!fileObj || !consent) return;
    setErr("");
    setBusy(true);
    try {
      const res = await commitImport(fileObj, sourceTypeOf(src), true);
      setResult(res);
      refreshRecords();
    } catch (e) {
      setErr(e instanceof Error ? e.message : "导入失败");
    } finally {
      setBusy(false);
    }
  };

  const remove = async (id: string) => {
    setErr("");
    try {
      await deleteImportRecord(id);
      refreshRecords();
    } catch (e) {
      setErr(e instanceof Error ? e.message : "删除失败");
    }
  };

  const rows = preview?.rows ?? 0;
  const personalChunks = records.reduce((s, r) => s + (r.chunks || 0), 0);
  const done = result !== null;

  return (
    <>
      <TopBar active="import" />
      {err && <div className="chatErr" role="alert">{err}</div>}
      <div className="shell">
        <main className="page">
          <div className="inner" style={{ maxWidth: 1080 }}>
            <h1>导入聊天记录</h1>
            <div className="sub">
              把自己导出的微信 / QQ 聊天记录变成可提问的私人知识库。只解析你上传的文件，不读取账号数据。
            </div>

            <div className="wsteps">
              <div className="wstep done">
                <div className="sn"><Icon name="check" style={{ width: 11, height: 11 }} /></div>
                <div className="lb">选择来源</div>
              </div>
              <div className="wline" />
              <div className={`wstep ${done ? "done" : "on"}`}>
                <div className="sn">{done ? <Icon name="check" style={{ width: 11, height: 11 }} /> : 2}</div>
                <div className="lb">上传与预览</div>
              </div>
              <div className="wline" />
              <div className={`wstep ${done ? "on" : ""}`}>
                <div className="sn">3</div>
                <div className="lb">确认导入</div>
              </div>
            </div>

            <div className="impbody">
              <div className="mainc">
                <div className="block">
                  <div className="bh">来源</div>
                  <div className="srcs">
                    {SOURCES.map((s) => (
                      <div
                        key={s.key}
                        className={`src ${src === s.key ? "on" : ""}`}
                        onClick={() => { setSrc(s.key); setPreview(null); setResult(null); setErr(""); }}
                      >
                        <div className="ic">
                          <Icon name={s.icon} className="i" style={s.key === "file" ? { color: "var(--tx2)" } : undefined} />
                        </div>
                        <div>
                          <div className="t">{s.t}</div>
                          <div className="d">{s.d}{src === s.key ? " · 已选择" : ""}</div>
                        </div>
                      </div>
                    ))}
                  </div>
                  {(src === "wechat" || src === "qq") && (
                    <div
                      style={{
                        marginTop: 10,
                        border: "1px solid var(--bd)",
                        borderRadius: 10,
                        background: "var(--bg2, #faf8f5)",
                        padding: "10px 12px",
                        fontSize: 11.5,
                        lineHeight: 1.85,
                        color: "var(--tx2)",
                      }}
                    >
                      <b style={{ color: "var(--tx)" }}>
                        {src === "wechat" ? "从微信导出聊天记录" : "从 QQ 导出聊天记录"}
                      </b>
                      <div style={{ marginTop: 4 }}>
                        {src === "wechat" ? (
                          <>
                            微信客户端不支持网页直接读取或跳转勾选聊天，网页也无权访问你的微信账号数据。请按以下任一种方式导出后再上传：
                            <br />
                            ① 电脑版微信 → 进入某个聊天 → 右上角「···」→ 聊天记录迁移与备份 / 导出为文本，保存为 TXT；
                            <br />
                            ② 手机微信 → 长按消息「多选」→ 选择需要的消息 → 「···」→ 逐条复制，粘贴到下方「剪贴板粘贴」；
                            <br />
                            ③ 使用第三方导出工具生成 CSV，再回到这里上传。
                          </>
                        ) : (
                          <>
                            QQ 电脑版 → 打开聊天窗口 → 右上角「···」或消息管理器 → 导出消息记录，选择 TXT 格式保存后上传。
                            <br />
                            也可以长按/框选需要的消息复制，粘贴到「剪贴板粘贴」来源。
                          </>
                        )}
                      </div>
                    </div>
                  )}
                </div>

                <div className="block">
                  {src === "clipboard" ? (
                    <>
                      <div className="bh">粘贴文本</div>
                      <input
                        className="inp"
                        placeholder="给这次导入起个名字（可选，默认「剪贴板文本」）"
                        value={clipTitle}
                        maxLength={60}
                        onChange={(e) => setClipTitle(e.target.value)}
                        style={{ marginBottom: 8, width: "100%" }}
                      />
                      <textarea
                        className="inp"
                        placeholder="把聊天记录 / 笔记粘贴到这里（支持「2024-01-01 12:00 昵称」时间戳格式、冒号对话格式，或普通段落）"
                        value={clipText}
                        rows={10}
                        onChange={(e) => setClipText(e.target.value)}
                        style={{ width: "100%", resize: "vertical" }}
                      />
                      <div className="acts" style={{ marginTop: 8 }}>
                        <button className="btn ghost" onClick={readClipboard}>读取剪贴板</button>
                        <button className="btn" onClick={importClip} disabled={!clipText.trim()}>
                          开始导入
                        </button>
                        <span className="hint">
                          {clipMsg || "与文件导入同一套解析和切片逻辑，导入后可随时删除"}
                        </span>
                      </div>
                    </>
                  ) : (
                    <>
                      <div className="bh">
                    上传文件{" "}
                    <span className="tag mute" style={{ fontWeight: 400 }}>
                      已选 {fileObj ? 1 : 0} 个
                    </span>
                  </div>
                  <div
                    className={`drop ${over ? "over" : ""}`}
                    onClick={() => inputRef.current?.click()}
                    onDragOver={(e) => { e.preventDefault(); setOver(true); }}
                    onDragLeave={() => setOver(false)}
                    onDrop={(e) => { e.preventDefault(); setOver(false); pick(e.dataTransfer.files); }}
                  >
                    <div className="di"><Icon name="up" style={{ width: 17, height: 17 }} /></div>
                    <div className="t">把文件拖到这里，或 <b>点击选择</b></div>
                    <div className="h">
                      {fileObj?.name ?? "尚未选择文件"} · CSV / TXT / Markdown 不超过 50 MB
                    </div>
                  </div>
                  <input
                    ref={inputRef}
                    type="file"
                    accept=".csv,.txt,.md,.markdown"
                    style={{ display: "none" }}
                    onChange={(e) => pick(e.target.files)}
                  />
                    </>
                  )}
                </div>

                <div className="block">
                  <div className="bh">
                    解析预览{" "}
                    <span className="tag ok" style={{ fontWeight: 400 }}>
                      {busy ? "正在解析…" : `识别到 ${rows.toLocaleString()} 条消息`}
                    </span>
                  </div>
                  {preview?.warnings?.length ? (
                    <div className="formerr" style={{ background: "var(--am-l)", color: "var(--am)", borderColor: "var(--am-l)" }}>
                      {preview.warnings.join("；")}
                    </div>
                  ) : null}
                  <table className="pv">
                    <thead>
                      <tr>
                        <th>时间</th>
                        <th>发送者</th>
                        <th style={{ width: "58%" }}>内容</th>
                        <th>类型</th>
                      </tr>
                    </thead>
                    <tbody>
                      {(preview?.sample ?? []).map((p, i) => (
                        <tr key={i}>
                          <td>{p.time}</td>
                          <td>{p.speaker}</td>
                          <td>{p.text}</td>
                          <td>文本</td>
                        </tr>
                      ))}
                      {!preview?.sample?.length && (
                        <tr><td colSpan={4} style={{ textAlign: "center", color: "var(--tx3)" }}>
                          上传文件后在这里预览解析结果
                        </td></tr>
                      )}
                    </tbody>
                  </table>
                  {preview?.detected_columns && (
                    <div className="detected">
                      {Object.entries(preview.detected_columns).map(([k, v]) => (
                        <span className="chip" key={k}>{k} → {v}</span>
                      ))}
                    </div>
                  )}
                </div>

                <div className="block" style={{ marginBottom: 0 }}>
                  <div className="consent" onClick={() => setConsent((v) => !v)}>
                    <div className={`cb ${consent ? "on" : ""}`}>
                      <Icon name="check" />
                    </div>
                    <div>我确认有权导入这些聊天记录，并知悉导入内容仅我本人可见，可随时删除。</div>
                  </div>
                  {done ? (
                    <div className="donebox">
                      <Icon name="check" className="i" />
                      {result.duplicated
                        ? `该文件已导入过，未重复入库（${result.rows.toLocaleString()} 条，${result.chunks} 个片段）。`
                        : `已完成导入 ${result.rows.toLocaleString()} 条消息，已切片 ${result.chunks} 条，现在可以去对话页提问。`}
                      <Link href="/chat" className="btn" style={{ marginLeft: "auto", textDecoration: "none" }}>
                        去提问
                      </Link>
                    </div>
                  ) : (
                    <div className="acts">
                      <button className="btn" onClick={start} disabled={!consent || !fileObj || busy || !preview}>
                        {busy ? "处理中…" : `开始导入 ${rows.toLocaleString()} 条`}
                      </button>
                      <button className="btn ghost" onClick={() => { setPreview(null); setFileObj(null); setResult(null); }}>
                        重新选择
                      </button>
                      <span className="hint">导入后自动切片并向量化，可在对话页提问</span>
                    </div>
                  )}
                </div>
              </div>

              <div className="side">
                <div className="block">
                  <div className="bh">
                    <Icon name="shield" className="i" style={{ color: "var(--gr)" }} />
                    导入边界
                  </div>
                  <div className="tip">
                    <div className="li"><Icon name="check" /><div>只接受你主动导出的 <b>CSV / TXT / Markdown</b> 或手动粘贴的文字，不读取账号数据或备份文件。</div></div>
                    <div className="li"><Icon name="check" /><div><b>截图 OCR 暂不支持</b>：图片解析不了文字，请先把图里的文字复制出来再粘贴导入。</div></div>
                    <div className="li"><Icon name="check" /><div>解析在本机完成，原文不入公共知识库。</div></div>
                    <div className="li"><Icon name="check" /><div>导入内容仅你本人可见，独立存放，可一键删除，不影响校园库。</div></div>
                  </div>
                </div>

                <div className="block">
                  <div className="bh">本次导入</div>
                  <div className="st2"><span>消息数</span><b>{rows.toLocaleString()}</b></div>
                  <div className="st2"><span>预计切片</span><b>{rows ? `${Math.ceil(rows / 6)} 条` : "—"}</b></div>
                  <div className="st2"><span>来源类型</span><b>{preview ? typeLabel(preview.source_type) : "—"}</b></div>
                  <div className="st2"><span>存放位置</span><b>个人知识库</b></div>
                </div>

                <div className="block" style={{ marginBottom: 0 }}>
                  <div className="bh">导入记录</div>
                  {records.length === 0 ? (
                    <div style={{ fontSize: 11, color: "var(--tx3)" }}>暂无导入记录</div>
                  ) : (
                    records.slice(0, 6).map((r) => (
                      <div className="impRec" key={r.id}>
                        <div className="t" title={r.filename}>{r.filename}</div>
                        <div className="m">{typeLabel(r.source_type)} · {r.rows} 条 · {r.chunks} 片段</div>
                        <span className="del" title="删除" onClick={() => remove(r.id)}>
                          <Icon name="trash" className="i" />
                        </span>
                      </div>
                    ))
                  )}
                </div>

                <div className="block" style={{ marginBottom: 0 }}>
                  <div className="bh">
                    <Icon name="lock" className="i" style={{ color: "var(--red)" }} />
                    隐私
                  </div>
                  <div className="tip">
                    可在 <b>个人中心 → 隐私与数据</b> 导出或删除本次导入。删除后 24 小时内从索引中清除。
                  </div>
                </div>
              </div>
            </div>
          </div>
        </main>
      </div>
      <div className="status">
        <span>个人知识库 {personalChunks.toLocaleString()} 条片段</span>
        <span>共 {records.length} 次导入</span>
        <span className="sp"><i className="dotg" />解析服务正常</span>
      </div>
    </>
  );
}
