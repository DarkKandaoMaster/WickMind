"use client";

// 登录 / 注册（游戏风，施工-游戏 §4.2）：整屏是首页 kid 插画（public/game/home-kid.webp）的模糊版做背景，
// 左边小灯大号站着打招呼（字幕气泡），右边奶油面板（.g-sheet）里是表单，.g-btn 大按钮。
// 学段 = 角色卡：登录页"演示账号一键进入"五张卡（点了直接 POST /api/auth/demo 进去），注册页选学段也是这五张卡（单选）。
// 卡的画风按学段的 profile.scene_style：kid 暖色童趣 / teen 冷色沉稳 / 没有（大学）= 方格纸墨色。
// 学段列表来自 GET /api/catalog（store/catalog.ts，拿不到退回 lib/stages.ts）；scene_style 来自 GET /api/pack?pack_id=（免登录），
// 拿不到时卡片一律按大学的墨色画。卡上一句话 = 课程名 · 该学段默认教材（都来自 catalog）。
// 功能与原 components/auth-form.tsx 一致：同样的校验与错误提示，成功后整页跳回 ?next=（safeNext 只收站内路径）。

import { Suspense, useEffect, useState } from "react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { api, errorText, httpStatus, safeNext, type CatalogStage } from "@/lib/api";
import { FALLBACK_CATALOG } from "@/lib/stages";
import { cn } from "@/lib/utils";
import { useAuth } from "@/store/auth";
import { shortVolume, useCatalog } from "@/store/catalog";
import { EntryIcon, LampFigure, TickIcon } from "@/components/game/icons";

const NAME_RE = /^[一-龥A-Za-z0-9_]{2,20}$/;

type Look = "kid" | "teen" | "uni";
type StageX = CatalogStage & { pack_name?: string };

export function GameAuth({ mode }: { mode: "login" | "register" }) {
  return (
    <Suspense fallback={null}>
      <GameAuthView mode={mode} />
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

/** 各学段的画风：按 catalog 里出现的课程包各拉一次 /api/pack，取 profile.scene_style */
function useStageLooks(stages: CatalogStage[]): Record<string, Look> {
  const [styles, setStyles] = useState<Record<string, Record<string, string | null>>>({});
  const packs = [...new Set(stages.map((s) => s.pack))].sort().join(",");
  useEffect(() => {
    let alive = true;
    for (const id of packs.split(",").filter(Boolean)) {
      api
        .pack(id)
        .then((p) => {
          if (!alive) return;
          const m: Record<string, string | null> = {};
          for (const pr of p.profiles ?? []) m[pr.id] = pr.scene_style ?? null;
          setStyles((s) => ({ ...s, [id]: m }));
        })
        .catch(() => undefined);
    }
    return () => {
      alive = false;
    };
  }, [packs]);
  const out: Record<string, Look> = {};
  for (const s of stages) {
    const st = styles[s.pack]?.[s.profile];
    out[s.id] = st === "kid" || st === "teen" ? st : "uni";
  }
  return out;
}

function GameAuthView({ mode }: { mode: "login" | "register" }) {
  const params = useSearchParams();
  const rawNext = params.get("next");
  const next = safeNext(rawNext);
  const login = useAuth((s) => s.login);
  const register = useAuth((s) => s.register);
  const demo = useAuth((s) => s.demo);
  const catalog = useCatalog((s) => s.catalog);
  const loadCatalog = useCatalog((s) => s.load);
  const stages = (catalog ?? FALLBACK_CATALOG).stages as StageX[];
  const defaultStage = (catalog ?? FALLBACK_CATALOG).default.stage;
  const looks = useStageLooks(stages);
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

  const hello = isRegister ? "欢迎加入！先选一个角色，再填好名字和密码，就能开始闯关啦。" : "你好，我是小灯！登录接着闯关，或者挑一个角色直接进来玩。";

  return (
    <main className={cn("g-root g-kid g-au", isRegister && "g-au-register")}>
      <div className="g-au-bg" aria-hidden />
      <div className="g-au-wrap">
        <section className="g-au-hero" aria-label="WickMind 小灯">
          <div className="g-au-brand">
            <LampFigure />
            <span>
              WickMind <i>·</i> 小灯
            </span>
          </div>
          <div className="g-au-lamp">
            <span className={cn("g-au-lampfig", busy && "busy")}>
              <LampFigure />
            </span>
            <div className="g-au-say" role="status">
              <span className="who">小灯</span>
              {hello}
            </div>
          </div>

          <div className="g-au-roles">
            <h2>
              {isRegister ? "选择你的学段" : "演示账号一键进入"}
              <span className="g-au-chip">{isRegister ? "之后可以再改" : "免注册"}</span>
            </h2>
            <div className="g-au-grid" role={isRegister ? "radiogroup" : undefined} aria-label={isRegister ? "学段" : "演示账号"}>
              {stages.map((s, i) => (
                <RoleCard
                  key={s.id}
                  stage={s}
                  index={i}
                  look={looks[s.id] ?? "uni"}
                  tone={stages.slice(0, i).filter((x) => (looks[x.id] ?? "uni") === (looks[s.id] ?? "uni")).length % 2}
                  mode={isRegister ? "pick" : "demo"}
                  selected={isRegister && s.id === stageId}
                  busy={busy}
                  onClick={() => (isRegister ? setPicked(s.id) : void enterDemo(s.id))}
                />
              ))}
            </div>
          </div>
        </section>

        <section className="g-sheet g-au-sheet" aria-label={isRegister ? "注册" : "登录"}>
          <h2>{isRegister ? "注册" : "登录"}</h2>
          <p className="g-au-sub">{isRegister ? "注册后，小灯会记住你的学段、教材和闯关进度。" : "登录后接着上次的进度闯关。"}</p>
          <form onSubmit={submit} noValidate className="g-au-form">
            {isRegister && <Field id="reg-name" label="姓名" value={displayName} onChange={setDisplayName} autoComplete="name" autoFocus hint="小灯怎么称呼你" />}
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
            {isRegister && <Field id="reg-confirm" label="再输一次密码" type="password" value={confirm} onChange={setConfirm} autoComplete="new-password" />}
            {isRegister && (
              <p className="g-au-picked">
                学段：<b>{stages.find((s) => s.id === stageId)?.name ?? ""}</b>
                <span>（点角色卡换）</span>
              </p>
            )}

            {error && (
              <p role="alert" className="g-au-err">
                {error}
              </p>
            )}

            <button type="submit" disabled={busy !== null} className="g-btn lg g-au-submit">
              {busy === "form" ? "请稍候…" : isRegister ? "注册并开始" : "登录"}
            </button>
          </form>

          <div className="g-au-switch">
            {isRegister ? (
              <>
                已经有账号了？
                <Link href={`/login${nextQuery}`} prefetch={false}>
                  去登录
                </Link>
              </>
            ) : (
              <>
                第一次来？
                <Link href={`/register${nextQuery}`} prefetch={false}>
                  注册一个账号
                </Link>
              </>
            )}
          </div>
        </section>
      </div>
    </main>
  );
}

const ICONS: Record<Look, [string, string]> = { kid: ["book", "map"], teen: ["planet", "tree"], uni: ["board", "board"] };

function RoleCard({
  stage,
  index,
  look,
  tone,
  mode,
  selected,
  busy,
  onClick,
}: {
  stage: StageX;
  index: number;
  look: Look;
  tone: number;
  mode: "demo" | "pick";
  selected: boolean;
  busy: string | null;
  onClick: () => void;
}) {
  const tb = stage.textbooks[0];
  const tbLabel = tb ? [tb.short, shortVolume(tb.volume)].filter(Boolean).join(" ") : "";
  const line = [stage.pack_name, tbLabel].filter(Boolean).join(" · ");
  const entering = busy === stage.id;
  return (
    <button
      type="button"
      role={mode === "pick" ? "radio" : undefined}
      aria-checked={mode === "pick" ? selected : undefined}
      disabled={mode === "demo" && busy !== null}
      onClick={onClick}
      className={cn("g-au-role", look, `t${tone}`, selected && "on", entering && "entering")}
    >
      <span className="lv">Lv.{index + 1}</span>
      <span className="emb" aria-hidden>
        <EntryIcon name={ICONS[look][tone]} teen={look !== "kid"} />
      </span>
      <b>{stage.name}</b>
      <small>{stage.grades}</small>
      {line && <em>{line}</em>}
      {mode === "demo" && <span className="go">{entering ? "正在进入…" : "一键进入 →"}</span>}
      {selected && <TickIcon className="tick" />}
    </button>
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
    <div className="g-au-field">
      <label htmlFor={id}>
        {label}
        {hint && <span>{hint}</span>}
      </label>
      <input id={id} type={type} value={value} onChange={(e) => onChange(e.target.value)} autoComplete={autoComplete} autoFocus={autoFocus} />
    </div>
  );
}
