"use client";

import { useEffect, useRef, useState } from "react";

/** Web Speech API 类型（浏览器私有前缀，TS 标准库没有） */
type SpeechRecognitionLike = {
  lang: string;
  continuous: boolean;
  interimResults: boolean;
  start: () => void;
  stop: () => void;
  onresult: ((e: { results: ArrayLike<ArrayLike<{ transcript: string }> & { isFinal: boolean }> }) => void) | null;
  onerror: ((e: { error?: string }) => void) | null;
  onend: (() => void) | null;
};

type Ctor = new () => SpeechRecognitionLike;

function getRecognition(): SpeechRecognitionLike | null {
  if (typeof window === "undefined") return null;
  const w = window as unknown as { SpeechRecognition?: Ctor; webkitSpeechRecognition?: Ctor };
  const C = w.SpeechRecognition ?? w.webkitSpeechRecognition;
  if (!C) return null;
  const rec = new C();
  rec.lang = "zh-CN";
  rec.continuous = false;
  rec.interimResults = false;
  return rec;
}

/**
 * 语音输入共用组件（P0-4）：Web Speech API 实时转写，结果填入回调可编辑。
 * 浏览器不支持（如 Firefox/无 HTTPS 的 headless）时给出明确提示，不伪造能力。
 */
export function VoiceInput({
  onTranscript,
  compact = false,
}: {
  onTranscript: (text: string) => void;
  compact?: boolean;
}) {
  const [listening, setListening] = useState(false);
  const [text, setText] = useState("");
  const [err, setErr] = useState("");
  const recRef = useRef<SpeechRecognitionLike | null>(null);

  useEffect(() => () => recRef.current?.stop(), []);

  const start = () => {
    setErr("");
    const rec = getRecognition();
    if (!rec) {
      setErr("当前浏览器不支持语音识别（需要 Chrome / Edge），可直接键盘输入。");
      return;
    }
    recRef.current = rec;
    rec.onresult = (e) => {
      let t = "";
      for (let i = 0; i < e.results.length; i++) t += e.results[i][0].transcript;
      setText(t);
    };
    rec.onerror = (e) => {
      const code = e?.error ?? "";
      setErr(
        code === "not-allowed" || code === "service-not-allowed"
          ? "麦克风授权被拒绝，请在浏览器地址栏允许麦克风后重试。"
          : `识别失败（${code || "unknown"}），请重试或改用键盘输入。`
      );
      setListening(false);
    };
    rec.onend = () => setListening(false);
    try {
      rec.start();
      setListening(true);
      setText("");
    } catch {
      setErr("无法启动录音，请检查麦克风占用情况。");
    }
  };

  const stop = () => {
    recRef.current?.stop();
    setListening(false);
  };

  const confirm = () => {
    const t = text.trim();
    if (!t) return;
    onTranscript(t);
    setText("");
    setErr("");
  };

  return (
    <div
      style={{
        padding: compact ? 8 : 12,
        border: "1px solid var(--line, #e5e0da)",
        borderRadius: 10,
        marginTop: 8,
        background: "var(--card, #fff)",
        fontSize: 12,
      }}
    >
      <div style={{ display: "flex", gap: 8, alignItems: "center" }}>
        <button
          className="send"
          style={{ width: "auto", padding: "6px 14px", flexShrink: 0 }}
          onClick={listening ? stop : start}
        >
          {listening ? "停止" : "开始说话"}
        </button>
        {listening && (
          <span style={{ color: "var(--red)", fontSize: 11 }}>
            正在聆听，请对麦克风讲话…
          </span>
        )}
        {!listening && text.trim() && (
          <button
            className="send"
            style={{ width: "auto", padding: "6px 14px", flexShrink: 0 }}
            onClick={confirm}
          >
            使用这段文字
          </button>
        )}
      </div>
      {(text || err) && (
        <textarea
          value={err || text}
          readOnly={!!err}
          onChange={(e) => !err && setText(e.target.value)}
          placeholder="转写结果会出现在这里，可手动修改后使用"
          rows={2}
          style={{
            width: "100%",
            boxSizing: "border-box",
            marginTop: 8,
            border: "1px solid var(--line, #e5e0da)",
            borderRadius: 8,
            padding: 8,
            fontSize: 12,
            color: err ? "var(--red)" : "var(--tx)",
            resize: "vertical",
          }}
        />
      )}
    </div>
  );
}
