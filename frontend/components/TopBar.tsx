"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { BrandMark } from "./BrandMark";
import { getCachedUser } from "@/lib/api";
import { NotificationCenter } from "./NotificationCenter";
import { GlobalSearch } from "./GlobalSearch";

type NavKey = "home" | "chat" | "kb" | "import" | "services" | "profile";

const NAV: { key: NavKey; label: string; href: string }[] = [
  { key: "home", label: "首页", href: "/home" },
  { key: "chat", label: "AI 对话", href: "/chat" },
  { key: "kb", label: "知识库", href: "/kb" },
  { key: "import", label: "导入记录", href: "/import" },
  { key: "services", label: "校园服务", href: "/services" },
];

export function TopBar({ active }: { active: NavKey }) {
  const [avatarText, setAvatarText] = useState("游");
  const [avatar, setAvatar] = useState("");

  useEffect(() => {
    const sync = () => {
      const u = getCachedUser();
      setAvatarText(u?.avatar_text ?? "游");
      setAvatar(u?.avatar ?? "");
    };
    sync();
    window.addEventListener("storage", sync);
    return () => window.removeEventListener("storage", sync);
  }, []);

  return (
    <header className="top">
      <Link href="/home" style={{ display: "flex", alignItems: "center", gap: 12, textDecoration: "none" }}>
        <BrandMark variant="white" size={30} />
        <div>
          <div className="bn">校园智能助手</div>
          <div className="bs">湖南师范大学 · HUNNU</div>
        </div>
      </Link>
      <nav className="tnav">
        {NAV.map((item) => (
          <Link key={item.key} href={item.href} className={item.key === active ? "on" : ""}>
            {item.label}
          </Link>
        ))}
      </nav>
      <div className="tright">
        <GlobalSearch />
        <NotificationCenter />
        <Link
          href="/profile"
          className="tav"
          title="个人中心"
          style={{ textDecoration: "none", overflow: "hidden", padding: 0 }}
        >
          {avatar ? (
            // eslint-disable-next-line @next/next/no-img-element
            <img src={avatar} alt="头像" style={{ width: "100%", height: "100%", objectFit: "cover" }} />
          ) : (
            avatarText
          )}
        </Link>
      </div>
    </header>
  );
}

export type { NavKey };
