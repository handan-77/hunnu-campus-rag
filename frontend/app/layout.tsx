import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "校园智能助手 · 湖南师范大学",
  description: "问政策、查办事、导入聊天记录，回答带条款引用，可定位原文。",
};

export default function RootLayout({
  children,
}: {
  children: React.ReactNode;
}) {
  return (
    <html lang="zh-CN">
      <body>{children}</body>
    </html>
  );
}
