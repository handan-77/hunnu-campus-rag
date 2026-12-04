"use client";

import { useRef, useState } from "react";
import { Icon } from "./icons";
import { uploadAttachment, type ImportCommit } from "@/lib/api";

/**
 * 附件上传共用组件（P0-3）：点击弹文件选择器，XHR 上传带进度与失败提示。
 * 上传成功后文件入库个人知识库，提问时 AI 可引用。
 */
export function AttachButton({
  onUploaded,
  compact = false,
}: {
  onUploaded?: (file: ImportCommit) => void;
  compact?: boolean;
}) {
  const inputRef = useRef<HTMLInputElement>(null);
  const [progress, setProgress] = useState<number | null>(null);
  const [name, setName] = useState("");
  const [err, setErr] = useState("");
  const [done, setDone] = useState<ImportCommit | null>(null);

  const pick = () => {
    setErr("");
    inputRef.current?.click();
  };

  const upload = async (file: File) => {
    if (file.size > 10 * 1024 * 1024) {
      setErr("文件超过 10MB，请拆分后再上传。");
      return;
    }
    setName(file.name);
    setDone(null);
    setProgress(0);
    try {
      const rec = await uploadAttachment(file, setProgress);
      setProgress(null);
      setDone(rec);
      onUploaded?.(rec);
    } catch (e) {
      setProgress(null);
      setErr(e instanceof Error ? e.message : "上传失败，请重试");
    }
  };

  return (
    <>
      <input
        ref={inputRef}
        type="file"
        accept=".txt,.csv,.md,.markdown,.json"
        style={{ display: "none" }}
        onChange={(e) => {
          const f = e.target.files?.[0];
          e.target.value = "";
          if (f) upload(f);
        }}
      />
      <span className={`chip ${progress != null || done ? "on" : ""}`} onClick={pick} style={{ position: "relative" }}>
        <Icon name="doc" className="i" />
        {compact ? "" : "附件"}
      </span>
      {(progress != null || done || err || name) && (
        <div
          style={{
            position: "absolute",
            marginTop: 30,
            padding: 10,
            border: "1px solid var(--line, #e5e0da)",
            borderRadius: 10,
            background: "var(--card, #fff)",
            fontSize: 11,
            boxShadow: "0 8px 24px rgba(0,0,0,.12)",
            zIndex: 30,
            minWidth: 220,
          }}
        >
          {progress != null && (
            <>
              <div>正在上传「{name}」… {progress}%</div>
              <div style={{ height: 4, background: "var(--line,#eee)", borderRadius: 2, marginTop: 6 }}>
                <div
                  style={{
                    width: `${progress}%`,
                    height: "100%",
                    background: "var(--red)",
                    borderRadius: 2,
                    transition: "width .2s",
                  }}
                />
              </div>
            </>
          )}
          {progress == null && done && (
            <div style={{ color: "var(--ok, #2e7d32)" }}>
              ✅ 「{done.filename}」已入库（{done.chunks} 片段），提问时 AI 会自动引用
            </div>
          )}
          {progress == null && !done && err && <div style={{ color: "var(--red)" }}>❌ {err}</div>}
        </div>
      )}
    </>
  );
}
