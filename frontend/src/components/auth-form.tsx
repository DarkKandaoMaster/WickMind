"use client";

// 登录 / 注册：左侧墨色品牌区（小灯大图 + 一句定位 + 六种学习方式图标；手机压成顶部一条）+ 右侧点阵底上 440 宽白面板
// （标题 20/700、标签 14/500 + 44 高输入框、墨色 44 高主按钮）。
// 登录 = 用户名 + 密码，表单下方"演示账号一键进入"（五个学段，POST /api/auth/demo）；
// 注册 = 姓名 + 学段 + 用户名 + 密码 ×2（不要邀请码），成功即登录。
// 学段列表来自 GET /api/catalog（免登录，store/catalog.ts）；接口拿不到时退回 lib/stages.ts 的五档常量。
// 成功后整页跳回 ?next=（只接受站内相对路径，默认 /）：整页跳转能丢掉未登录时的路由缓存与上一个身份的数据。

import { Suspense, useEffect, useState } from "react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { BookOpen, Clapperboard, FileText, ListChecks, MessageCircle, SquareTerminal, type LucideIcon } from "lucide-react";
import { Mascot } from "@/components/mascot";
import { errorText, httpStatus, safeNext, type CatalogStage } from "@/lib/api";
import { FALLBACK_CATALOG } from "@/lib/stages";
import { cn } from "@/lib/utils";
import { useAuth } from "@/store/auth";
import { useCatalog } from "@/store/catalog";

const NAME_RE = /^[一-龥A-Za-z0-9_]{2,20}$/;

export function AuthForm({ mode }: { mode: "login" | "register" }) {
  return (
    <Suspense fallback={null}>
      <AuthFormView mode={mode} />
    </Suspense>
  );
}

function failText(err: unknown): string {
  const code = httpStatus(err);
  return code === 401
    ? "用户名或密码不对"
    : code === 409
      ? "这个用户名已经有人用了"
      : code === 422
        ? errorText(err) || "填写的格式不对"
        : code === 404
          ? "后端还没有开放这个功能"
          : errorText(err) || "出错了，请再试一次";
}

function AuthFormView({ mode }: { mode: "login" | "register" }) {
  const params = useSearchParams();
  const rawNext = params.get("next");
  const next = safeNext(rawNext);
  const login = useAuth((s) => s.login);
  const register = useAuth((s) => s.register);
  const demo = useAuth((s) => s.demo);
  const catalog = useCatalog((s) => s.catalog);
  const loadCatalog = useCatalog((s) => s.load);
  const stages = (catalog ?? FALLBACK_CATALOG).stages;
  const defaultStage = (catalog ?? FALLBACK_CATALOG).default.stage;
  const [displayName, setDisplayName] = useState("");
  const [picked, setPicked] = useState<string | null>(null);
  const stageId = picked && stages.some((x) => x.id === picked) ? picked : defaultStage;
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [confirm, setConfirm] = useState("");
  const [error, setError] = useState<string | null>(null);
  /** 正在提交：form = 登录 / 注册表单，其它 = 正在进入的演示学段 id */
  const [busy, setBusy] = useState<string | null>(null);
  const isRegister = mode === "register";
  // 登录 / 注册互相切换时把 next 带过去
  const nextQuery = rawNext && next !== "/" ? `?next=${encodeURIComponent(next)}` : "";

  useEffect(() => {
    void loadCatalog();
  }, [loadCatalog]);

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    const name = username.trim();
    const shown = displayName.trim();
    if (isRegister && (shown.length < 2 || shown.length > 20)) return setError("姓名要 2～20 个字");
    if (!NAME_RE.test(name)) return setError("用户名 2～20 个字符，只能用中文、字母、数字和下划线");
    if (password.length < 6) return setError("密码至少 6 位");
    if (isRegister && password !== confirm) return setError("两次输入的密码不一样");
    setBusy("form");
    setError(null);
    try {
      if (isRegister) await register({ username: name, password, display_name: shown, stage_id: stageId });
      else await login(name, password);
      window.location.assign(next);
    } catch (err) {
      setError(failText(err));
      setBusy(null);
    }
  };

  const enterDemo = async (id: string) => {
    setBusy(id);
    setError(null);
    try {
      await demo(id);
      window.location.assign(next);
    } catch (err) {
      setError(failText(err));
      setBusy(null);
    }
  };

  return (
    <main className="flex min-h-dvh flex-1 flex-col lg:flex-row">
      <BrandPanel busy={busy !== null} />

      <div className="paper-grid flex min-w-0 flex-1 flex-col items-center justify-center px-4 py-8 sm:py-12">
        <section className="panel fade-in box-border flex w-[440px] max-w-full flex-col gap-5 p-6 shadow-[0_8px_28px_rgba(22,33,59,0.06)] sm:p-9">
          <div className="flex flex-col gap-1">
            <h1 className="fs-20 m-0 font-bold">{isRegister ? "注册" : "登录"}</h1>
            <p className="m-0 text-[13px] text-ink-2">{isRegister ? "注册后，小灯会记住你的学段、教材和学习进度。" : "登录后接着上次的进度学。"}</p>
          </div>
          <form onSubmit={submit} noValidate className="m-0 flex flex-col gap-4">
            {isRegister && (
              <>
                <Field id="reg-name" label="姓名" value={displayName} onChange={setDisplayName} autoComplete="name" autoFocus hint="小灯怎么称呼你" />
                <StagePicker stages={stages} value={stageId} onChange={setPicked} />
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

            <button type="submit" disabled={busy !== null} className="btn btn-ink btn-lg w-full">
              {busy === "form" ? "请稍候…" : isRegister ? "注册并登录" : "登录"}
            </button>
          </form>

          {!isRegister && <DemoEntry stages={stages} busy={busy} onPick={enterDemo} />}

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
                第一次用？
                <Link href={`/register${nextQuery}`} prefetch={false} className="font-medium text-ink">
                  注册
                </Link>
              </>
            )}
          </div>
        </section>
      </div>
    </main>
  );
}

/** 六种学习方式（品牌区图标行；只是产品介绍，不随课程包变） */
const MODES: { label: string; icon: LucideIcon }[] = [
  { label: "对话", icon: MessageCircle },
  { label: "动画", icon: Clapperboard },
  { label: "绘本", icon: BookOpen },
  { label: "编程", icon: SquareTerminal },
  { label: "练习", icon: ListChecks },
  { label: "讲义", icon: FileText },
];

/**
 * 品牌区：桌面 = 左侧墨色整栏（小灯大图 + 名字 + 一句定位 + 一句说明 + 六种学习方式图标行）；
 * 手机 = 顶部一条（小灯 + 名字 + 定位）。提交中小灯换"思考中"。
 */
function BrandPanel({ busy }: { busy: boolean }) {
  return (
    <aside aria-label="WickMind 小灯" className="relative flex shrink-0 overflow-hidden bg-ink text-white lg:w-[44%] lg:max-w-[620px]">
      {/* 手机：顶部一条 */}
      <div className="flex w-full items-center gap-3 px-4 py-3 lg:hidden">
        <Mascot size={34} onDark state={busy ? "thinking" : "idle"} />
        <div className="flex min-w-0 flex-col leading-tight">
          <span className="text-[16px] font-bold">WickMind · 小灯</span>
          <span className="truncate text-[12px] text-on-ink-2">K12 到大学的 AI 学习助教</span>
        </div>
      </div>

      {/* 桌面：整栏 */}
      <div className="hidden w-full flex-col justify-between gap-10 px-12 py-12 lg:flex xl:px-16">
        <div className="flex items-center gap-2.5 text-[16px] font-bold">
          <Mascot size={24} onDark />
          WickMind
        </div>

        <div className="flex flex-col gap-7">
          <div className="relative w-fit">
            <span aria-hidden className="absolute -inset-10 rounded-full bg-[radial-gradient(circle,rgba(217,150,43,0.22),transparent_68%)]" />
            <Mascot size={128} onDark state={busy ? "thinking" : "listening"} className="relative" />
          </div>
          <div className="flex flex-col gap-3">
            <h2 className="fs-36 m-0 font-bold">
              WickMind <span className="text-amber">·</span> 小灯
            </h2>
            <p className="fs-20 m-0 font-medium text-white">K12 到大学的 AI 学习助教</p>
            <p className="fs-14 m-0 max-w-[420px] text-on-ink-2">
              选好学段和教材，按课学习：随时问小灯，让它做动画、讲故事、出练习、带你写代码，回答都标出教材出处，学到哪儿一目了然。
            </p>
          </div>
          <ul aria-label="六种学习方式" className="m-0 grid max-w-[440px] list-none grid-cols-6 gap-2 p-0">
            {MODES.map(({ label, icon: Icon }) => (
              <li key={label} className="flex flex-col items-center gap-1.5">
                <span className="flex size-11 items-center justify-center rounded-lg border border-on-ink-line bg-white/[0.04]">
                  <Icon className="size-5 text-amber" aria-hidden />
                </span>
                <span className="text-[12px] text-on-ink-2">{label}</span>
              </li>
            ))}
          </ul>
        </div>

        <p className="m-0 text-[12px] text-on-ink-2">每个学段都有演示账号，免注册，一键体验。</p>
      </div>
    </aside>
  );
}

/** 注册页的"学段"单选（五档；学段决定课程包与默认教材，之后可在顶栏改） */
function StagePicker({ stages, value, onChange }: { stages: CatalogStage[]; value: string; onChange: (id: string) => void }) {
  return (
    <fieldset className="m-0 flex flex-col gap-1.5 border-0 p-0">
      <legend className="mb-1.5 flex w-full items-baseline justify-between p-0 text-[14px] font-medium">
        学段
        <span className="text-[12px] font-normal text-ink-2">之后可以再改</span>
      </legend>
      <div role="radiogroup" aria-label="学段" className="grid grid-cols-2 gap-2">
        {stages.map((s) => {
          const on = s.id === value;
          return (
            <button
              key={s.id}
              type="button"
              role="radio"
              aria-checked={on}
              onClick={() => onChange(s.id)}
              className={cn(
                "flex cursor-pointer items-center gap-2 rounded-md border bg-panel px-3 py-2 text-left transition-colors",
                on ? "border-ink" : "border-btn-line hover:bg-chip",
              )}
            >
              <span
                aria-hidden
                className={cn(
                  "box-border flex size-4 shrink-0 items-center justify-center rounded-full border-[1.5px]",
                  on ? "border-ink" : "border-btn-line",
                )}
              >
                {on && <span className="size-2 rounded-full bg-ink" />}
              </span>
              <span className="flex min-w-0 flex-col leading-tight">
                <span className="text-[14px] font-medium text-ink">{s.name}</span>
                <span className="text-[12px] text-ink-2">{s.grades}</span>
              </span>
            </button>
          );
        })}
      </div>
    </fieldset>
  );
}

/** 登录页表单下方：五个学段的演示账号，点一下直接登录（不用注册） */
function DemoEntry({ stages, busy, onPick }: { stages: CatalogStage[]; busy: string | null; onPick: (id: string) => void }) {
  return (
    <div className="flex flex-col gap-2.5 border-t border-line-soft pt-5">
      <div className="flex items-center gap-2 text-[14px] font-medium">
        演示账号一键进入
        <span className="chip chip-amber">免注册</span>
      </div>
      <div className="grid grid-cols-2 gap-2">
        {stages.map((s) => (
          <button
            key={s.id}
            type="button"
            disabled={busy !== null}
            onClick={() => onPick(s.id)}
            className="btn h-auto min-h-11 flex-col items-start gap-0.5 px-3 py-2 text-left last:odd:col-span-2"
          >
            <span className="text-[14px] font-medium">{busy === s.id ? "正在进入…" : s.name}</span>
            <span className="text-[12px] text-ink-2">{s.grades}</span>
          </button>
        ))}
      </div>
    </div>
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
}: {
  id: string;
  label: string;
  value: string;
  onChange: (v: string) => void;
  type?: string;
  autoComplete?: string;
  autoFocus?: boolean;
  hint?: string;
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
        className="field field-lg"
      />
    </div>
  );
}
