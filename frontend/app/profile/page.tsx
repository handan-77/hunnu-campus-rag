"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import { TopBar } from "@/components/TopBar";
import { Icon } from "@/components/icons";
import {
  deletePersonalKb,
  exportProfile,
  getCachedUser,
  getMe,
  getPreferences,
  getProfileLogs,
  getToken,
  listConversations,
  listImportRecords,
  logout,
  patchMe,
  patchPreferences,
  type LogItem,
  type Preferences,
  type User,
} from "@/lib/api";

/** 把用户选择的图片压缩成小尺寸 data URL（≤320px、JPEG），避免超大 base64 撑爆请求体。 */
function compressImage(file: File, max = 320): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onerror = () => reject(new Error("读取图片失败"));
    reader.onload = () => {
      const img = new Image();
      img.onerror = () => reject(new Error("图片解析失败"));
      img.onload = () => {
        const scale = Math.min(1, max / Math.max(img.width, img.height));
        const w = Math.round(img.width * scale);
        const h = Math.round(img.height * scale);
        const canvas = document.createElement("canvas");
        canvas.width = w;
        canvas.height = h;
        const ctx = canvas.getContext("2d");
        if (!ctx) return reject(new Error("浏览器不支持画布"));
        ctx.drawImage(img, 0, 0, w, h);
        resolve(canvas.toDataURL("image/jpeg", 0.82));
      };
      img.src = String(reader.result);
    };
    reader.readAsDataURL(file);
  });
}

export default function ProfilePage() {
  const router = useRouter();
  const [user, setUser] = useState<User | null>(null);
  const [convs, setConvs] = useState(0);
  const [chunks, setChunks] = useState(0);
  const [imports, setImports] = useState(0);
  const [prefs, setPrefs] = useState<Preferences | null>(null);
  const [logs, setLogs] = useState<LogItem[]>([]);
  const [showLogs, setShowLogs] = useState(false);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const [avBusy, setAvBusy] = useState(false);
  const avRef = useRef<HTMLInputElement>(null);

  const refresh = useCallback(() => {
    setUser(getCachedUser());
    // 从服务端拉最新资料（含头像），并刷新本地缓存
    getMe().then(setUser).catch(() => {});
    listConversations().then((c) => setConvs(c.length)).catch(() => {});
    listImportRecords()
      .then((r) => {
        setImports(r.length);
        setChunks(r.reduce((s, x) => s + (x.chunks || 0), 0));
      })
      .catch(() => {});
    getPreferences().then(setPrefs).catch((e) => setErr(e instanceof Error ? e.message : "读取偏好失败"));
  }, []);

  /** 选择本地图片 → 压缩 → PATCH /api/auth/me */
  const pickAvatar = async (files: FileList | null) => {
    if (!files || files.length === 0) return;
    const f = files[0];
    if (!f.type.startsWith("image/")) {
      setErr("请选择图片文件（jpg / png / webp）");
      return;
    }
    setErr("");
    setAvBusy(true);
    try {
      const dataUrl = await compressImage(f);
      const updated = await patchMe({ avatar: dataUrl });
      setUser(updated);
    } catch (e) {
      setErr(e instanceof Error ? e.message : "头像更新失败");
    } finally {
      setAvBusy(false);
      if (avRef.current) avRef.current.value = "";
    }
  };

  useEffect(() => {
    if (!getToken()) {
      router.replace("/login");
      return;
    }
    refresh();
  }, [router, refresh]);

  const toggle = async (key: keyof Preferences) => {
    if (!prefs) return;
    const next = { ...prefs, [key]: !prefs[key] };
    setPrefs(next); // 乐观更新
    setErr("");
    try {
      setPrefs(await patchPreferences({ [key]: next[key] }));
    } catch (e) {
      setPrefs(prefs); // 回滚
      setErr(e instanceof Error ? e.message : "保存偏好失败");
    }
  };

  const openLogs = async () => {
    setShowLogs((v) => !v);
    if (!showLogs) {
      try {
        setLogs(await getProfileLogs(50));
      } catch (e) {
        setErr(e instanceof Error ? e.message : "读取日志失败");
      }
    }
  };

  const doExport = async () => {
    setBusy(true);
    setErr("");
    try {
      await exportProfile();
    } catch (e) {
      setErr(e instanceof Error ? e.message : "导出失败");
    } finally {
      setBusy(false);
    }
  };

  const doDelete = async () => {
    if (!window.confirm("确定删除个人知识库吗？这会清空全部导入记录与个人片段，不可恢复。")) return;
    setBusy(true);
    setErr("");
    try {
      await deletePersonalKb();
      refresh();
    } catch (e) {
      setErr(e instanceof Error ? e.message : "删除失败");
    } finally {
      setBusy(false);
    }
  };

  const doLogout = async () => {
    try { await logout(); } catch { /* 登出失败也清本地会话 */ }
    router.replace("/login");
  };

  return (
    <>
      <TopBar active="profile" />
      {err && <div className="chatErr" role="alert">{err}</div>}
      <div className="shell">
        <main className="page">
          <div className="inner" style={{ maxWidth: 1100 }}>
            <h1>个人中心</h1>
            <div className="sub">管理账号绑定、知识库权限与数据导出。</div>

            <div className="cols">
              <div className="cl">
                <div className="prof">
                  <input
                    ref={avRef}
                    type="file"
                    accept="image/*"
                    style={{ display: "none" }}
                    onChange={(e) => pickAvatar(e.target.files)}
                  />
                  <div
                    className="pav"
                    role="button"
                    tabIndex={0}
                    title="点击更换头像"
                    onClick={() => !avBusy && avRef.current?.click()}
                    onKeyDown={(e) => {
                      if (e.key === "Enter" && !avBusy) avRef.current?.click();
                    }}
                    style={{
                      cursor: avBusy ? "wait" : "pointer",
                      position: "relative",
                      overflow: "hidden",
                      padding: 0,
                    }}
                  >
                    {user?.avatar ? (
                      // eslint-disable-next-line @next/next/no-img-element
                      <img
                        src={user.avatar}
                        alt="头像"
                        style={{ width: "100%", height: "100%", objectFit: "cover" }}
                      />
                    ) : (
                      user?.avatar_text ?? "游"
                    )}
                    <div
                      style={{
                        position: "absolute",
                        inset: 0,
                        background: "rgba(0,0,0,.38)",
                        color: "#fff",
                        fontSize: 10,
                        display: "flex",
                        alignItems: "center",
                        justifyContent: "center",
                        opacity: 0,
                        transition: "opacity .15s",
                      }}
                      onMouseEnter={(e) => (e.currentTarget.style.opacity = "1")}
                      onMouseLeave={(e) => (e.currentTarget.style.opacity = "0")}
                    >
                      {avBusy ? "上传中…" : "更换头像"}
                    </div>
                  </div>
                  <div className="n">{user?.name ?? "—"}</div>
                  <div className="d">
                    {user ? `${user.college} · ${user.grade} · 学号 ${user.student_id}` : "未登录"}
                  </div>
                  <div className="meta">
                    <div><b>{convs}</b><span>对话</span></div>
                    <div><b>{chunks}</b><span>个人片段</span></div>
                    <div><b>{imports}</b><span>已导入文件</span></div>
                  </div>
                </div>

                <div className="blk" style={{ marginTop: 12 }}>
                  <div className="blkh">
                    <Icon name="lock" className="i" style={{ color: "var(--red)" }} />
                    账号与登录
                  </div>
                  <div className="bind">
                    <div className="bic"><Icon name="mail" /></div>
                    <div>
                      <div className="t">邮箱</div>
                      <div className="d">{user?.email ?? "未填写"}</div>
                    </div>
                    <div className="bindlink">{user?.email ? "已绑定" : "未绑定"}</div>
                  </div>
                  <div className="bind">
                    <div className="bic"><Icon name="id" /></div>
                    <div>
                      <div className="t">学号</div>
                      <div className="d">{user?.student_id ?? "未填写"}</div>
                    </div>
                    <div className="bindlink">已认证</div>
                  </div>
                  <div className="bind">
                    <div className="bic"><Icon name="wechat" /></div>
                    <div>
                      <div className="t">微信</div>
                      <div className="d">官方扫码登录需企业主体资质，个人项目暂未接入</div>
                    </div>
                    <div className="bindlink mute">未接入</div>
                  </div>
                  <div className="bind">
                    <div className="bic"><Icon name="qq" /></div>
                    <div>
                      <div className="t">QQ</div>
                      <div className="d">QQ 互联仅对已备案主体开放，个人项目暂未接入</div>
                    </div>
                    <div className="bindlink mute">未接入</div>
                  </div>
                  <div className="bind" style={{ cursor: "pointer" }} onClick={doLogout}>
                    <div className="bic"><Icon name="arrow" /></div>
                    <div>
                      <div className="t">退出登录</div>
                      <div className="d">清除本机会话，需重新登录</div>
                    </div>
                    <div className="bindlink mute">→</div>
                  </div>
                </div>
              </div>

              <div className="cr">
                <div className="blk">
                  <div className="blkh">
                    <Icon name="book" className="i" style={{ color: "var(--red)" }} />
                    知识库权限
                  </div>
                  <div className="perm">
                    <div>
                      <div className="t">校园知识库</div>
                      <div className="d">公共制度与通知，只读</div>
                    </div>
                    <div className="r"><span className="tag mute">只读</span></div>
                  </div>
                  <div className="perm">
                    <div>
                      <div className="t">个人知识库</div>
                      <div className="d">{chunks} 条片段 · 来自 {imports} 次导入</div>
                    </div>
                    <div className="r"><span className="tag ok">可读可写</span></div>
                  </div>
                  <div className="perm">
                    <div>
                      <div className="t">检索隔离</div>
                      <div className="d">开启后个人库与校园库分路召回</div>
                    </div>
                    <div className="r">
                      <button
                        className={`sw ${prefs?.isolate_personal_kb ? "" : "off"}`}
                        onClick={() => toggle("isolate_personal_kb")}
                        aria-label="检索隔离"
                      />
                    </div>
                  </div>
                </div>

                <div className="blk">
                  <div className="blkh">
                    <Icon name="shield" className="i" style={{ color: "var(--red)" }} />
                    隐私与数据<span className="r">仅你本人可见</span>
                  </div>
                  <div className="pref" onClick={doExport} style={{ cursor: "pointer" }}>
                    <div>
                      <div className="t">导出全部数据</div>
                      <div className="d">对话、个人知识库与导入记录，打包为 zip</div>
                    </div>
                    <div className="r"><Icon name="export" style={{ width: 15, height: 15 }} /></div>
                  </div>
                  <div className="pref" onClick={doDelete} style={{ cursor: "pointer" }}>
                    <div>
                      <div className="t">删除个人知识库</div>
                      <div className="d">删除后从索引清除，不可恢复</div>
                    </div>
                    <div className="r" style={{ color: "var(--red)" }}>
                      <Icon name="trash" style={{ width: 15, height: 15 }} />
                    </div>
                  </div>
                  <div className="pref" onClick={openLogs} style={{ cursor: "pointer" }}>
                    <div>
                      <div className="t">登录与导入日志</div>
                      <div className="d">最近 50 条</div>
                    </div>
                    <div className="r">{showLogs ? "收起" : "查看 →"}</div>
                  </div>
                  {showLogs && (
                    <div className="logbox">
                      {logs.length === 0 ? (
                        <div style={{ color: "var(--tx3)" }}>暂无日志</div>
                      ) : (
                        logs.map((l, i) => (
                          <div className="logline" key={i}>
                            <span className="tm">{l.at}</span>
                            <b>{l.action}</b>
                            <span>{l.detail}</span>
                          </div>
                        ))
                      )}
                    </div>
                  )}
                </div>

                <div className="blk" style={{ marginBottom: 0 }}>
                  <div className="blkh">
                    <Icon name="grid" className="i" style={{ color: "var(--red)" }} />
                    偏好设置
                  </div>
                  <div className="pref" onClick={() => toggle("deep_think_default")} style={{ cursor: "pointer" }}>
                    <div>
                      <div className="t">默认开启深度思考</div>
                      <div className="d">复杂问题走稠密 + BM25 混合召回，速度略慢</div>
                    </div>
                    <div className="r">
                      <button className={`sw ${prefs?.deep_think_default ? "" : "off"}`} aria-label="默认深度思考" />
                    </div>
                  </div>
                  <div className="pref" onClick={() => toggle("require_citation")} style={{ cursor: "pointer" }}>
                    <div>
                      <div className="t">回答必须显示引用</div>
                      <div className="d">关闭后仍会校验，但不在正文标注编号</div>
                    </div>
                    <div className="r">
                      <button className={`sw ${prefs?.require_citation ? "" : "off"}`} aria-label="显示引用" />
                    </div>
                  </div>
                  <div className="pref" onClick={() => toggle("refuse_without_source")} style={{ cursor: "pointer" }}>
                    <div>
                      <div className="t">无来源时直接说明</div>
                      <div className="d">不调用模型猜测，直接返回“证据不足”</div>
                    </div>
                    <div className="r">
                      <button className={`sw ${prefs?.refuse_without_source ? "" : "off"}`} aria-label="无来源拒答" />
                    </div>
                  </div>
                </div>
              </div>
            </div>
          </div>
        </main>
      </div>
      <div className="status">
        <span>账号状态：{user ? "正常" : "未登录"}</span>
        <span>注册时间：{user?.created_at ?? "—"}</span>
        <span className="sp"><i className="dotg" />同步正常{busy ? " · 处理中…" : ""}</span>
      </div>
    </>
  );
}
