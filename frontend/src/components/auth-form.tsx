"use client";

// 登录 / 注册：纸面卡片居中 + 衬线标题 + 墨色主按钮；用户名 + 密码（注册再输一次确认），错误提示行。
// 成功后回首页（useAuth 里已经按账号刷新学段 / 会话列表 / 首页三卡）。

import { useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { Mascot } from "@/components/mascot";
import { errorText, httpStatus } from "@/lib/api";
import { useAuth } from "@/store/auth";

const NAME_RE = /^[一-龥A-Za-z0-9_]{2,20}$/;

export function AuthForm({ mode }: { mode: "login" | "register" }) {
  const router = useRouter();
  const login = useAuth((s) => s.login);
  const register = useAuth((s) => s.register);
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [confirm, setConfirm] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const isRegister = mode === "register";

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    const name = username.trim();
    if (!NAME_RE.test(name)) return setError("用户名 2～20 个字符，只能用中文、字母、数字和下划线");
    if (password.length < 6) return setError("密码至少 6 位");
    if (isRegister && password !== confirm) return setError("两次输入的密码不一样");
    setBusy(true);
    setError(null);
    try {
      if (isRegister) await register(name, password);
      else await login(name, password);
      router.push("/");
    } catch (err) {
      const code = httpStatus(err);
      setError(
        code === 401
          ? "用户名或密码不对"
          : code === 409
            ? "这个用户名已经有人用了"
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
        <Link href="/" className="flex items-center gap-2.5 self-start">
          <Mascot theme="meadow" size={28} />
          <span className="font-serif text-[19px] font-bold">WickMind</span>
        </Link>
        <div className="flex flex-col gap-1.5 border-b border-border-soft pb-4">
          <h1 className="font-serif text-[28px] font-bold leading-tight">{isRegister ? "注册账号" : "登录"}</h1>
          <p className="text-[13.5px] leading-[1.6] text-muted-foreground">
            {isRegister ? "注册后，这台电脑上的学习记录会并入新账号。" : "登录后学习记录跟着账号走。不登录也能直接用。"}
          </p>
        </div>

        <Field label="用户名" value={username} onChange={setUsername} autoComplete="username" autoFocus />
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
              <Link href="/login" className="font-semibold text-foreground underline underline-offset-2">
                去登录
              </Link>
            </>
          ) : (
            <>
              还没有账号？
              <Link href="/register" className="font-semibold text-foreground underline underline-offset-2">
                注册一个
              </Link>
            </>
          )}
          <span className="mx-2">·</span>
          <Link href="/" className="underline underline-offset-2 hover:text-foreground">
            先不登录
          </Link>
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
}: {
  label: string;
  value: string;
  onChange: (v: string) => void;
  type?: string;
  autoComplete?: string;
  autoFocus?: boolean;
  hint?: string;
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
        className="h-12 rounded-xl border bg-background px-3.5 text-[15px] outline-none transition-colors focus:border-primary/60 focus:bg-card"
      />
    </label>
  );
}
