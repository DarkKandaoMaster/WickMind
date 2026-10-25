"use client";

// 登录 / 注册：纸面卡片居中 + 衬线标题 + 墨色主按钮，错误提示行。
// 登录 = 用户名 + 密码；注册 = 邀请码（老师给，决定老师 / 学生与班级）+ 姓名 + 用户名 + 密码 ×2，成功即登录。
// 成功后整页跳回 ?next=（只接受站内相对路径，默认 /）：整页跳转能丢掉未登录时的路由缓存与上一个身份的数据。

import { Suspense, useState } from "react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { Mascot } from "@/components/mascot";
import { errorText, httpStatus, safeNext } from "@/lib/api";
import { useAuth } from "@/store/auth";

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
  const [invite, setInvite] = useState("");
  const [displayName, setDisplayName] = useState("");
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [confirm, setConfirm] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const isRegister = mode === "register";
  // 登录 / 注册互相切换时把 next 带过去
  const nextQuery = rawNext && next !== "/" ? `?next=${encodeURIComponent(next)}` : "";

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
    <main className="flex flex-1 items-center justify-center bg-desk px-4 py-10">
      <form
        onSubmit={submit}
        noValidate
        className="flex w-full max-w-[420px] flex-col gap-5 rounded-[6px] bg-card px-10 pb-9 pt-10 shadow-paper"
      >
        <div className="flex items-center gap-2.5 self-start">
          <Mascot size={28} />
          <span className="font-serif text-[19px] font-bold">WickMind</span>
        </div>
        <div className="flex flex-col gap-1.5 border-b border-border-soft pb-4">
          <h1 className="font-serif text-[28px] font-bold leading-tight">{isRegister ? "注册账号" : "登录"}</h1>
          <p className="text-[13.5px] leading-[1.6] text-muted-foreground">
            {isRegister ? "凭老师发的邀请码注册，注册后直接登录。" : "登录后继续上课、做作业。"}
          </p>
        </div>

        {isRegister && (
          <>
            <Field
              label="邀请码"
              value={invite}
              onChange={(v) => setInvite(cleanInvite(v))}
              autoComplete="off"
              autoFocus
              hint="8 位，找老师要"
              mono
            />
            <Field label="姓名" value={displayName} onChange={setDisplayName} autoComplete="name" hint="老师看到的名字" />
          </>
        )}
        <Field label="用户名" value={username} onChange={setUsername} autoComplete="username" autoFocus={!isRegister} hint={isRegister ? "登录用" : undefined} />
        <Field
          label="密码"
          type="password"
          value={password}
          onChange={setPassword}
          autoComplete={isRegister ? "new-password" : "current-password"}
          hint={isRegister ? "至少 6 位" : undefined}
        />
        {isRegister && <Field label="再输一次密码" type="password" value={confirm} onChange={setConfirm} autoComplete="new-password" />}

        {error && (
          <p role="alert" className="-mt-1 rounded-lg bg-danger-soft px-3 py-2 text-[13.5px] text-danger">
            {error}
          </p>
        )}

        <button
          type="submit"
          disabled={busy}
          className="ink-button h-12 rounded-xl text-[15px] font-semibold transition-opacity hover:opacity-90 disabled:opacity-60"
        >
          {busy ? "请稍候…" : isRegister ? "注册并登录" : "登录"}
        </button>

        <p className="text-center text-[13.5px] text-muted-foreground">
          {isRegister ? (
            <>
              已经有账号了？
              <Link href={`/login${nextQuery}`} prefetch={false} className="font-semibold text-foreground underline underline-offset-2">
                去登录
              </Link>
            </>
          ) : (
            <>
              还没有账号？
              <Link href={`/register${nextQuery}`} prefetch={false} className="font-semibold text-foreground underline underline-offset-2">
                用邀请码注册
              </Link>
            </>
          )}
        </p>
      </form>
    </main>
  );
}

function Field({
  label,
  value,
  onChange,
  type = "text",
  autoComplete,
  autoFocus,
  hint,
  mono,
}: {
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
    <label className="flex flex-col gap-1.5">
      <span className="flex items-baseline justify-between text-[13.5px] font-medium text-foreground-2">
        {label}
        {hint && <span className="text-[12px] font-normal text-muted-foreground">{hint}</span>}
      </span>
      <input
        type={type}
        value={value}
        onChange={(e) => onChange(e.target.value)}
        autoComplete={autoComplete}
        autoFocus={autoFocus}
        spellCheck={mono ? false : undefined}
        autoCapitalize={mono ? "characters" : undefined}
        className={
          "h-12 rounded-xl border bg-background px-3.5 text-[15px] outline-none transition-colors focus:border-primary/60 focus:bg-card" +
          (mono ? " font-mono tracking-[0.18em] uppercase" : "")
        }
      />
    </label>
  );
}
