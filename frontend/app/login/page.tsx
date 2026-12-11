"use client";

import { useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import Link from "next/link";
import { BrandMark } from "@/components/BrandMark";
import { Icon } from "@/components/icons";
import {
  getToken, getOAuthConfig, login, loginWithCode, oauthCallback, oauthStart, register,
  requestLoginCode, sendEmailCode, registerWithEmail, loginWithEmail,
  type OAuthProvider, type User,
} from "@/lib/api";

type Tab = "mail" | "email" | "sid" | "code";
type Mode = "login" | "register";

const OAUTH_NAME: Record<string, string> = { wechat: "微信", qq: "QQ" };
const EMAIL_RE = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;

export default function LoginPage() {
  const router = useRouter();
  const [tab, setTab] = useState<Tab>("mail");
  const [mode, setMode] = useState<Mode>("login");
  const [agree, setAgree] = useState(true);

  /* 邮箱 / 学号登录注册（原有） */
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [name, setName] = useState("");
  const [college, setCollege] = useState("");
  const [grade, setGrade] = useState("");
  const [studentId, setStudentId] = useState("");

  /* 学号/邮箱 验证码登录（原有） */
  const [code, setCode] = useState("");
  const [codeSent, setCodeSent] = useState(false);
  const [devCode, setDevCode] = useState("");
  const [countdown, setCountdown] = useState(0);
  const [willCreate, setWillCreate] = useState(false);

  /* 邮箱验证码注册/登录（独立验证码与倒计时） */
  const [mailEmail, setMailEmail] = useState("");
  const [mailCode, setMailCode] = useState("");
  const [mailCodeSent, setMailCodeSent] = useState(false);
  const [mailDevCode, setMailDevCode] = useState("");
  const [mailCountdown, setMailCountdown] = useState(0);
  const [mailRegistered, setMailRegistered] = useState(false);
  const [mailName, setMailName] = useState("");
  const [mailCollege, setMailCollege] = useState("");
  const [mailGrade, setMailGrade] = useState("");
  const [mailStudentId, setMailStudentId] = useState("");
  const [mailPassword, setMailPassword] = useState("");

  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const [oauth, setOauth] = useState<OAuthProvider[]>([]);

  useEffect(() => {
    if (countdown <= 0) return;
    const t = window.setTimeout(() => setCountdown((c) => c - 1), 1000);
    return () => window.clearTimeout(t);
  }, [countdown]);

  useEffect(() => {
    if (mailCountdown <= 0) return;
    const t = window.setTimeout(() => setMailCountdown((c) => c - 1), 1000);
    return () => window.clearTimeout(t);
  }, [mailCountdown]);

  useEffect(() => {
    if (getToken()) {
      router.replace("/home");
      return;
    }
    getOAuthConfig().then(setOauth).catch(() => {});

    const params = new URLSearchParams(window.location.search);
    const oauthCode = params.get("code");
    const provider = params.get("state");
    if (oauthCode && provider && OAUTH_NAME[provider]) {
      window.history.replaceState(null, "", window.location.pathname);
      setBusy(true);
      oauthCallback(provider, oauthCode)
        .then(() => router.replace("/home"))
        .catch((e) => setErr(e instanceof Error ? e.message : "第三方登录失败"))
        .finally(() => setBusy(false));
    }
  }, [router]);

  const oauthBy = (p: string) => oauth.find((o) => o.provider === p);

  const oauthLogin = async (p: "wechat" | "qq") => {
    setErr("");
    const label = OAUTH_NAME[p];
    const o = oauthBy(p);
    if (!o?.enabled || !o.client_id) {
      setErr(`${label}登录暂未开放：${o?.note ?? "平台应用未配置"}。配置后即可直接使用，当前请用邮箱或账号密码登录。`);
      return;
    }
    if (!o.has_secret) {
      setErr(`${label}登录已填写 AppID，但后端缺少 AppSecret，无法完成授权。请在管理端补全密钥后重试。`);
      return;
    }
    try {
      const { authorize_url } = await oauthStart(p);
      window.location.href = authorize_url;
    } catch (e) {
      setErr(e instanceof Error ? e.message : `${label}登录暂不可用，请使用邮箱或账号密码登录`);
    }
  };

  const switchTab = (t: Tab) => {
    setTab(t);
    if (t !== "mail") setMode("login");
    setErr("");
  };

  const submit = async () => {
    setErr("");
    if (!agree) {
      setErr("需阅读并同意用户协议与隐私政策后才能登录");
      return;
    }

    /* ---------- 邮箱验证码 ---------- */
    if (tab === "mail") {
      const em = mailEmail.trim().toLowerCase();
      if (!EMAIL_RE.test(em)) {
        setErr("请输入有效的邮箱地址");
        return;
      }
      if (mode === "register") {
        if (!mailCode.trim()) { setErr("请填写邮箱验证码"); return; }
        if (!mailName.trim() || !mailCollege.trim() || !mailGrade.trim() || !mailStudentId.trim()) {
          setErr("请填写姓名、学院、年级与学号");
          return;
        }
        if (mailPassword.length < 6) { setErr("请设置登录密码（至少 6 位）"); return; }
        setBusy(true);
        try {
          await registerWithEmail({
            email: em,
            code: mailCode.trim(),
            password: mailPassword,
            name: mailName.trim(),
            college: mailCollege.trim(),
            grade: mailGrade.trim(),
            student_id: mailStudentId.trim(),
          });
          sessionStorage.setItem("campus_just_created", "1");
          router.replace("/home");
        } catch (e) {
          setErr(e instanceof Error ? e.message : "注册失败，请稍后重试");
        } finally {
          setBusy(false);
        }
        return;
      }
      // 邮箱 + 密码登录
      if (!mailPassword) { setErr("请输入密码"); return; }
      setBusy(true);
      try {
        await loginWithEmail(em, mailPassword);
        router.replace("/home");
      } catch (e) {
        setErr(e instanceof Error ? e.message : "登录失败，请稍后重试");
      } finally {
        setBusy(false);
      }
      return;
    }

    /* ---------- 学号/邮箱 验证码登录（原有） ---------- */
    if (tab === "code") {
      if (!username.trim()) { setErr("请填写学号或校园邮箱"); return; }
      if (!code.trim()) { setErr("请填写验证码"); return; }
      setBusy(true);
      try {
        const res = await loginWithCode(username.trim(), code.trim());
        if (res.created) sessionStorage.setItem("campus_just_created", "1");
        router.replace("/home");
      } catch (e) {
        setErr(e instanceof Error ? e.message : "登录失败，请稍后重试");
      } finally {
        setBusy(false);
      }
      return;
    }

    /* ---------- 邮箱 / 学号 密码登录注册（原有） ---------- */
    if (!username.trim() || !password) { setErr("请填写账号和密码"); return; }
    if (mode === "register" && (!name.trim() || !college.trim() || !grade.trim() || !studentId.trim())) {
      setErr("请填写姓名、学院、年级与学号");
      return;
    }
    setBusy(true);
    try {
      if (mode === "login") {
        await login(username.trim(), password);
      } else {
        await register({
          username: username.trim(), password, name: name.trim(),
          college: college.trim(), grade: grade.trim(), student_id: studentId.trim(),
        });
      }
      router.replace("/home");
    } catch (e) {
      setErr(e instanceof Error ? e.message : "请求失败，请稍后重试");
    } finally {
      setBusy(false);
    }
  };

  /** 学号/邮箱 验证码（原有） */
  const sendCode = async () => {
    setErr("");
    const acc = username.trim();
    if (!acc) { setErr("请先填写学号或校园邮箱"); return; }
    setBusy(true);
    try {
      const res = await requestLoginCode(acc);
      setCodeSent(true);
      setCountdown(60);
      setWillCreate(!res.registered);
      setDevCode(res.dev_code ?? "");
      if (res.dev_code) setCode(res.dev_code);
    } catch (e) {
      setErr(e instanceof Error ? e.message : "验证码发送失败");
    } finally {
      setBusy(false);
    }
  };

  /** 邮箱验证码 */
  const sendMailCode = async () => {
    setErr("");
    const em = mailEmail.trim().toLowerCase();
    if (!EMAIL_RE.test(em)) { setErr("请输入有效的邮箱地址"); return; }
    setBusy(true);
    try {
      const res = await sendEmailCode(em, "register");
      setMailCodeSent(true);
      setMailCountdown(60);
      setMailRegistered(res.registered);
      setMailDevCode(res.dev_code ?? "");
      if (res.dev_code) setMailCode(res.dev_code);
    } catch (e) {
      setErr(e instanceof Error ? e.message : "邮件发送失败，请稍后重试");
    } finally {
      setBusy(false);
    }
  };

  const title = tab === "mail"
    ? (mode === "register" ? "邮箱注册" : "邮箱登录")
    : tab === "code" ? "验证码登录" : mode === "login" ? "登录" : "注册";
  const subtitle = tab === "mail"
    ? (mode === "register"
      ? "邮箱接收验证码完成注册，注册后即可用邮箱和密码登录。"
      : "用注册时的邮箱与密码登录，数据仅你本人可见。")
    : tab === "code"
    ? "用学号或校园邮箱接收 6 位验证码，未注册将自动创建账号。"
    : mode === "login"
    ? "使用校园邮箱或学号登录，数据仅你本人可见。"
    : "创建账号后，对话与个人知识库会跨设备同步。";

  return (
    <main className="split">
      <section className="left">
        <div className="lbrand">
          <BrandMark variant="white" size={38} className="mk" />
          <div>
            <div className="n">校园智能助手</div>
            <div className="v">湖南师范大学 · HUNNU CAMPUS AI</div>
          </div>
        </div>
        <div className="lmid">
          <h2>
            把校园制度
            <br />
            <em>问清楚、查到原文</em>
          </h2>
          <p>
            覆盖教务处、学工处、图书馆的制度与通知，回答带条款编号，点开就是原文。导入自己的聊天记录，也能一起问。
          </p>
        </div>
        <div className="pts">
          {[
            "回答末尾标注 [1][2]，可定位到具体条款",
            "没有依据时直接说“证据不足”，不编造条款",
            "个人聊天记录独立存放，可随时删除",
          ].map((t) => (
            <div className="pt" key={t}>
              <div className="pk"><Icon name="check" className="i" /></div>
              {t}
            </div>
          ))}
        </div>
        <svg className="scene" viewBox="0 0 790 210" preserveAspectRatio="none" aria-hidden>
          <g opacity=".22" fill="#fff">
            <polygon points="0,150 120,96 240,150 240,210 0,210" />
            <polygon points="150,164 300,104 450,164 450,210 150,210" />
            <polygon points="380,150 520,92 660,150 660,210 580,210" />
            <polygon points="580,168 720,108 860,168 860,210 580,210" />
          </g>
        </svg>
        <div className="lf">© 2026 湖南师范大学 · 校园智能助手 · 仅用于校内学习与咨询</div>
      </section>

      <section className="right">
        <div className="form">
          <h1>{title}</h1>
          <div className="s">{subtitle}</div>

          <div className="tabs">
            <a className={tab === "mail" ? "on" : ""} onClick={() => switchTab("mail")}>邮箱验证</a>
            <a className={tab === "email" ? "on" : ""} onClick={() => switchTab("email")}>邮箱登录</a>
            <a className={tab === "sid" ? "on" : ""} onClick={() => switchTab("sid")}>学号密码</a>
            <a className={tab === "code" ? "on" : ""} onClick={() => switchTab("code")}>验证码登录</a>
          </div>

          {/* ============ 邮箱验证码注册/登录 ============ */}
          {tab === "mail" && (
            <>
              <div className="lbl">邮箱地址</div>
              <div className="inp">
                <Icon name="mail" className="i" />
                <input
                  value={mailEmail}
                  onChange={(e) => setMailEmail(e.target.value.trim().slice(0, 120))}
                  placeholder="name@example.com"
                  type="email"
                  autoComplete="email"
                />
              </div>

              {mode === "register" && (
                <>
                  <div className="lbl">邮箱验证码</div>
                  <div style={{ display: "flex", gap: 8 }}>
                    <div className="inp" style={{ flex: 1 }}>
                      <Icon name="key" className="i" />
                      <input
                        value={mailCode}
                        onChange={(e) => setMailCode(e.target.value.replace(/\D/g, "").slice(0, 6))}
                        placeholder="6 位数字"
                        inputMode="numeric"
                        onKeyDown={(e) => { if (e.key === "Enter") submit(); }}
                      />
                    </div>
                    <button
                      className="btn ghost"
                      style={{ whiteSpace: "nowrap", minWidth: 104 }}
                      onClick={sendMailCode}
                      disabled={busy || mailCountdown > 0}
                    >
                      {mailCountdown > 0 ? `${mailCountdown}s 后重发` : mailCodeSent ? "重新获取" : "获取验证码"}
                    </button>
                  </div>
                  {mailDevCode && (
                    <div style={{ marginTop: 8, fontSize: 11, lineHeight: 1.7, color: "var(--tx2)", background: "var(--bg2, #faf8f5)", border: "1px dashed var(--bd)", borderRadius: 8, padding: "8px 10px" }}>
                      演示模式：未配置邮箱 SMTP，验证码已自动填入为 <b style={{ color: "var(--red)" }}>{mailDevCode}</b>。按 EMAIL_SETUP.md 配好邮箱授权码后将真实发邮件，此处不再显示。
                    </div>
                  )}
                  {mailRegistered && (
                    <div style={{ marginTop: 6, fontSize: 11, color: "var(--am, #b8860b)" }}>
                      该邮箱已注册，请切换到「邮箱登录」或直接填写密码。
                    </div>
                  )}

                  <div className="lbl">姓名</div>
                  <div className="inp"><Icon name="user" className="i" /><input value={mailName} onChange={(e) => setMailName(e.target.value)} placeholder="陈同学" /></div>
                  <div className="lbl">学院</div>
                  <div className="inp"><Icon name="book" className="i" /><input value={mailCollege} onChange={(e) => setMailCollege(e.target.value)} placeholder="信息科学与工程学院" /></div>
                  <div className="lbl">年级</div>
                  <div className="inp"><Icon name="cal" className="i" /><input value={mailGrade} onChange={(e) => setMailGrade(e.target.value)} placeholder="2025 级" /></div>
                  <div className="lbl">学号</div>
                  <div className="inp"><Icon name="id" className="i" /><input value={mailStudentId} onChange={(e) => setMailStudentId(e.target.value)} placeholder="2025123456" /></div>
                </>
              )}

              <div className="lbl">{mode === "register" ? "设置密码" : "密码"}</div>
              <div className="inp">
                <Icon name="key" className="i" />
                <input
                  type="password"
                  value={mailPassword}
                  onChange={(e) => setMailPassword(e.target.value)}
                  placeholder={mode === "register" ? "至少 6 位，注册后用于登录" : "注册时设置的密码"}
                  autoComplete={mode === "login" ? "current-password" : "new-password"}
                  onKeyDown={(e) => { if (e.key === "Enter") submit(); }}
                />
              </div>

              <div style={{ marginTop: 10, fontSize: 11, color: "var(--tx3)", lineHeight: 1.7 }}>
                {mode === "register"
                  ? "注册成功后，下次用邮箱 + 密码即可登录；验证码仅用于验证邮箱归属。"
                  : "忘记密码？请用「邮箱登录」下的验证码方式，或联系管理员重置。"}
              </div>
            </>
          )}

          {/* ============ 学号/邮箱 验证码登录（原有） ============ */}
          {tab === "code" && (
            <>
              <div className="lbl">学号 / 校园邮箱</div>
              <div className="inp">
                <Icon name="id" className="i" />
                <input value={username} onChange={(e) => setUsername(e.target.value)} placeholder="输入学号或邮箱，未注册将自动创建账号" autoComplete="username" />
              </div>
              <div className="lbl">验证码</div>
              <div style={{ display: "flex", gap: 8 }}>
                <div className="inp" style={{ flex: 1 }}>
                  <Icon name="key" className="i" />
                  <input value={code} onChange={(e) => setCode(e.target.value.replace(/\D/g, "").slice(0, 6))} placeholder="6 位数字" inputMode="numeric" onKeyDown={(e) => { if (e.key === "Enter") submit(); }} />
                </div>
                <button className="btn ghost" style={{ whiteSpace: "nowrap", minWidth: 104 }} onClick={sendCode} disabled={busy || countdown > 0}>
                  {countdown > 0 ? `${countdown}s 后重发` : codeSent ? "重新获取" : "获取验证码"}
                </button>
              </div>
              {devCode && (
                <div style={{ marginTop: 8, fontSize: 11, lineHeight: 1.7, color: "var(--tx2)", background: "var(--bg2, #faf8f5)", border: "1px dashed var(--bd)", borderRadius: 8, padding: "8px 10px" }}>
                  演示模式：未接入短信通道，验证码已自动填入为 <b style={{ color: "var(--red)" }}>{devCode}</b>，点「登录」即可。
                </div>
              )}
              {willCreate && <div style={{ marginTop: 6, fontSize: 11, color: "var(--am, #b8860b)" }}>该账号尚未注册，验证成功后将自动为你创建账号。</div>}
            </>
          )}

          {/* ============ 邮箱 / 学号 密码登录注册（原有） ============ */}
          {tab !== "code" && tab !== "mail" && (
            <>
              <div className="lbl">{tab === "email" ? "校园邮箱" : "学号"}</div>
              <div className="inp">
                <Icon name={tab === "email" ? "mail" : "id"} className="i" />
                <input value={username} onChange={(e) => setUsername(e.target.value)} placeholder={tab === "email" ? "chen@hunnu.edu.cn" : "2025****21"} autoComplete="username" />
              </div>
              {mode === "register" && (
                <>
                  <div className="lbl">姓名</div>
                  <div className="inp"><Icon name="user" className="i" /><input value={name} onChange={(e) => setName(e.target.value)} placeholder="陈同学" /></div>
                  <div className="lbl">学院</div>
                  <div className="inp"><Icon name="book" className="i" /><input value={college} onChange={(e) => setCollege(e.target.value)} placeholder="信息科学与工程学院" /></div>
                  <div className="lbl">年级</div>
                  <div className="inp"><Icon name="cal" className="i" /><input value={grade} onChange={(e) => setGrade(e.target.value)} placeholder="2025 级" /></div>
                  <div className="lbl">学号</div>
                  <div className="inp"><Icon name="id" className="i" /><input value={studentId} onChange={(e) => setStudentId(e.target.value)} placeholder="2025123456" /></div>
                </>
              )}
              <div className="lbl">密码</div>
              <div className="inp">
                <Icon name="key" className="i" />
                <input type="password" value={password} onChange={(e) => setPassword(e.target.value)} placeholder="请输入密码" autoComplete={mode === "login" ? "current-password" : "new-password"} onKeyDown={(e) => { if (e.key === "Enter") submit(); }} />
              </div>
            </>
          )}

          {err && <div className="formerr" role="alert">{err}</div>}

          <button className="btn go" onClick={submit} disabled={busy}>
            {busy ? "请稍候…" : tab === "mail" ? (mode === "register" ? "注册并登录" : "登录") : tab === "code" ? "验证码登录" : mode === "login" ? "登录" : "注册并登录"}
          </button>

          {tab === "mail" && (
            <div style={{ marginTop: 10, fontSize: 11, color: "var(--tx3)", lineHeight: 1.7 }}>
              {mode === "register" ? (
                <>已有账号？<a onClick={() => { setMode("login"); setErr(""); }} style={{ color: "var(--red)" }}>邮箱登录 →</a></>
              ) : (
                <>没有账号？<a onClick={() => { setMode("register"); setErr(""); }} style={{ color: "var(--red)" }}>邮箱注册 →</a></>
              )}
            </div>
          )}

          <div className="or"><i /><span>其他登录方式</span><i /></div>
          <div className="socials" style={{ gap: 16 }}>
            {(["wechat", "qq"] as const).map((p) => {
              const o = oauthBy(p);
              const usable = Boolean(o?.enabled && o.client_id && o.has_secret);
              return (
                <div key={p} className="soc" title={usable ? `使用${OAUTH_NAME[p]}账号登录` : `${OAUTH_NAME[p]}登录需企业主体资质认证，当前为个人项目未接入`} style={{ cursor: usable ? "pointer" : "not-allowed", opacity: usable ? 1 : 0.55, gap: 6 }} onClick={() => oauthLogin(p)}>
                  <Icon name={p} />
                  <span style={{ whiteSpace: "nowrap" }}>{OAUTH_NAME[p]}</span>
                  {!usable && <span style={{ fontSize: 9, color: "var(--tx3)", background: "var(--bg2, #f7f5f2)", borderRadius: 4, padding: "1px 4px", whiteSpace: "nowrap" }}>未接入</span>}
                </div>
              );
            })}
          </div>
          <div style={{ marginTop: 8, fontSize: 10.5, color: "var(--tx3)", lineHeight: 1.7 }}>
            微信 / QQ 官方扫码登录需企业主体资质（营业执照 + 认证费）。本项目为校园学习项目，暂未接入，请使用上方邮箱或账号密码登录。
          </div>

          <div className="agree">
            <div className={`cb ${agree ? "on" : ""}`} onClick={() => setAgree(!agree)}>{agree && <Icon name="check" className="i" />}</div>
            <div>我已阅读并同意 <a>《用户协议》</a> 与 <a>《隐私政策》</a>，知悉导入的聊天记录仅本人可见。</div>
          </div>

          <div className="guest">
            {tab === "code" ? (
              <><span style={{ margin: "0 6px" }}>·</span><Link href="/home" style={{ color: "var(--red)" }}>以游客身份体验 →</Link></>
            ) : mode === "login" ? (
              <>没有账号？<a onClick={() => { switchTab("mail"); setMode("register"); }} style={{ color: "var(--red)" }}>邮箱注册 →</a><span style={{ margin: "0 6px" }}>·</span><Link href="/home" style={{ color: "var(--red)" }}>以游客身份体验 →</Link></>
            ) : (
              <>已有账号？<a onClick={() => switchModeLogin()} style={{ color: "var(--red)" }}>返回登录 →</a></>
            )}
          </div>
        </div>
      </section>
    </main>
  );

  function switchModeLogin() {
    setMode("login");
    setErr("");
  }
}
