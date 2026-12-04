"use client";

/** 流式生成中的气泡（纯展示）：有增量时显示正文+闪烁光标，否则显示阶段提示。 */
import { BrandMark } from "@/components/BrandMark";

export function ThinkingBubble({ stage, streamBuf }: { stage: string; streamBuf: string }) {
  return (
    <div className="a">
      <BrandMark variant="red" size={27} className="aav" />
      <div className="abody" style={{ color: streamBuf ? undefined : "var(--tx3)" }}>
        {streamBuf ? (
          <>
            {/* 流式正文：边收边渲染，行尾光标提示仍在生成 */}
            <div style={{ whiteSpace: "pre-wrap" }}>{streamBuf}</div>
            <span
              aria-hidden
              style={{
                display: "inline-block",
                width: 7,
                height: 14,
                marginLeft: 2,
                verticalAlign: "-2px",
                background: "var(--red)",
                opacity: 0.75,
                animation: "blink 1s steps(1) infinite",
              }}
            />
          </>
        ) : (
          <>{stage || "正在检索校园知识库"}</>
        )}
      </div>
    </div>
  );
}
