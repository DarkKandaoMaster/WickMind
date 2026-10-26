"use client";

// 登录 / 注册（Login.dc.html）：点阵底上，品牌（小灯 40 + WickMind + 课程名）→ 420 宽白面板（标题 20/700、
// 标签 14/500 + 44 高输入框、墨色 44 高主按钮）→ 面板下一行小字。
// 登录 = 用户名 + 密码；注册 = 邀请码（老师给，决定老师 / 学生与班级）+ 姓名 + 用户名 + 密码 ×2，成功即登录。
// 成功后整页跳回 ?next=（只接受站内相对路径，默认 /）：整页跳转能丢掉未登录时的路由缓存与上一个身份的数据。
// 课堂扫码：/register?code=<学生邀请码>&next=/live 预填邀请码；带 next 打开时已经登录的人直接送去 next（不用再注册）。

import { Suspense, useEffect, useState } from "react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { Mascot } from "@/components/mascot";
import { errorText, httpStatus, safeNext } from "@/lib/api";
import { useAuth } from "@/store/auth";
import { useProfile } from "@/store/profile";

const NAME_RE = /^[一-龥A-Za-z0-9_]{2,20}$/;
const INVITE_RE = /^[A-Z0-9]{8}$/;

/** 邀请码输入：去掉空白、转大写、最多 8 位 */
const cleanInvite = (v: string) => v.replace(/\s+/g, "").toUpperCase().slice(0, 8);

export function AuthForm({ mode }: { mode: "login" | "register" }) {
  return (
    <Suspense fallback={null}>
      <AuthFormView mode={mode} />
    </Suspense>
  );
}

function AuthFormView({ mode }: { mode: "login" | "register" }) {
  const params = useSearchParams();
  const rawNext = params.get("next");
  const next = safeNext(rawNext);
  const login = useAuth((s) => s.login);
  const register = useAuth((s) => s.register);
  const course = useProfile((s) => s.pack?.name ?? "");
  const codeParam = cleanInvite(params.get("code") ?? "");
  const [invite, setInvite] = useState(codeParam);
  const refresh = useAuth((s) => s.refresh);
  const [displayName, setDisplayName] = useState("");
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [confirm, setConfirm] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const isRegister = mode === "register";
  // 登录 / 注册互相切换时把 next 带过去
  const nextQuery = rawNext && next !== "/" ? `?next=${encodeURIComponent(next)}` : "";

  // 带着 next 来的（扫码 / 被跳过来）：已经登录就直接去 next
  useEffect(() => {
    if (!rawNext) return;
    let alive = true;
    void refresh().then((u) => {
      if (alive && u) window.location.replace(next);
    });
    return () => {
      alive = false;
    };
  }, [rawNext, next, refresh]);

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    const name = username.trim();
    const shown = displayName.trim();
    if (isRegister) {
      if (!INVITE_RE.test(invite)) return setError("邀请码是 8 位字母和数字，找老师要");
      if (shown.length < 2 || shown.length > 20) return setError("姓名要 2～20 个字");
    }
    if (!NAME_RE.test(name)) return setError("用户名 2～20 个字符，只能用中文、字母、数字和下划线");
    if (password.length < 6) return setError("密码至少 6 位");
    if (isRegister && password !== confirm) return setError("两次输入的密码不一样");
    setBusy(true);
    setError(null);
    try {
      if (isRegister) await register(name, password, shown, invite);
      else await login(name, password);
      window.location.assign(next);
    } catch (err) {
      const code = httpStatus(err);
      setError(
        code === 401
          ? "用户名或密码不对"
          : code === 403
            ? "邀请码不对或已失效"
            : code === 409
              ? "这个用户名已经有人用了"
              : code === 422
                ? errorText(err) || "填写的格式不对"
                : code === 404
                  ? "后端还没有开放登录功能"
                  : errorText(err) || "出错了，请再试一次",
      );
      setBusy(false);
    }
  };

  return (
    <main className="paper-grid flex min-h-dvh flex-1 flex-col items-center justify-center gap-6 px-4 py-12">
      <div className="flex flex-col items-center gap-1.5">
        <div className="flex items-center gap-3">
          <Mascot size={40} />
          <span className="text-[22px] font-bold">WickMind</span>
        </div>
        {course && <span className="text-[12px] text-ink-2">{course}</span>}
      </div>

      <section className="panel box-border flex w-[420px] max-w-full flex-col gap-5 p-6 sm:p-9">
        <h1 className="m-0 text-[20px] font-bold">{isRegister ? "注册" : "登录"}</h1>
        <form onSubmit={submit} noValidate className="m-0 flex flex-col gap-4">
          {isRegister && (
            <>
              <Field
                id="reg-invite"
                label="邀请码"
                value={invite}
                onChange={(v) => setInvite(cleanInvite(v))}
                autoComplete="off"
                autoFocus={!codeParam}
                hint={codeParam ? "扫码已填好" : "8 位，找老师要"}
                mono
              />
              <Field id="reg-name" label="姓名" value={displayName} onChange={setDisplayName} autoComplete="name" autoFocus={!!codeParam} hint="老师看到的名字" />
            </>
          )}
          <Field
            id={isRegister ? "reg-username" : "login-username"}
            label="用户名"
            value={username}
            onChange={setUsername}
            autoComplete="username"
            autoFocus={!isRegister}
            hint={isRegister ? "登录用" : undefined}
          />
          <Field
            id={isRegister ? "reg-password" : "login-password"}
            label="密码"
            type="password"
            value={password}
            onChange={setPassword}
            autoComplete={isRegister ? "new-password" : "current-password"}
            hint={isRegister ? "至少 6 位" : undefined}
          />
          {isRegister && (
            <Field id="reg-confirm" label="再输一次密码" type="password" value={confirm} onChange={setConfirm} autoComplete="new-password" />
          )}

          {error && (
            <p role="alert" className="m-0 rounded-md bg-bad-soft px-3 py-2 text-[13px] text-bad">
              {error}
            </p>
          )}

          <button type="submit" disabled={busy} className="btn btn-ink h-11 w-full">
            {busy ? "请稍候…" : isRegister ? "注册并登录" : "登录"}
          </button>
        </form>
        <div className="text-center text-[13px] text-ink-2">
          {isRegister ? (
            <>
              已经有账号了？
              <Link href={`/login${nextQuery}`} prefetch={false} className="font-medium text-ink">
                去登录
              </Link>
            </>
          ) : (
            <>
              第一次用？向老师要邀请码，然后{" "}
              <Link href={`/register${nextQuery}`} prefetch={false} className="font-medium text-ink">
                注册
              </Link>
            </>
          )}
        </div>
      </section>

      <div className="text-[12px] text-ink-2">忘记密码请找老师重置</div>
    </main>
  );
}

function Field({
  id,
  label,
  value,
  onChange,
  type = "text",
  autoComplete,
  autoFocus,
  hint,
  mono,
}: {
  id: string;
  label: string;
  value: string;
  onChange: (v: string) => void;
  type?: string;
  autoComplete?: string;
  autoFocus?: boolean;
  hint?: string;
  mono?: boolean;
}) {
  return (
    <div className="flex flex-col gap-1.5">
      <label htmlFor={id} className="flex items-baseline justify-between text-[14px] font-medium">
        {label}
        {hint && <span className="text-[12px] font-normal text-ink-2">{hint}</span>}
      </label>
      <input
        id={id}
        type={type}
        value={value}
        onChange={(e) => onChange(e.target.value)}
        autoComplete={autoComplete}
        autoFocus={autoFocus}
        spellCheck={mono ? false : undefined}
        autoCapitalize={mono ? "characters" : undefined}
        className={"field h-11" + (mono ? " font-mono uppercase tracking-[0.18em]" : "")}
      />
    </div>
  );
}
