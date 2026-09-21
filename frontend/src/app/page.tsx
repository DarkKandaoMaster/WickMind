"use client";

import { useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { ArrowRight, ChevronRight, Eraser, Lightbulb, Loader2 } from "lucide-react";
import { api, type Mastery, type Pack, type Profile, type SessionSummary } from "@/lib/api";
import { MODALITY_LABEL } from "@/lib/theme";
import { Mascot } from "@/components/mascot";
import { cn } from "@/lib/utils";

export default function Home() {
  const router = useRouter();
  const [pack, setPack] = useState<Pack | null>(null);
  const [sessions, setSessions] = useState<SessionSummary[]>([]);
  const [mastery, setMastery] = useState<Mastery[]>([]);
  /** 掌握度按学段隔离：面板一次只看一个学段 */
  const [masteryProfile, setMasteryProfile] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [creating, setCreating] = useState<string | null>(null);

  useEffect(() => {
    Promise.all([api.pack(), api.listSessions(), api.mastery().catch(() => [] as Mastery[])])
      .then(([p, s, m]) => {
        setPack(p);
        setSessions(s);
        setMastery(m);
      })
      .catch((e: Error) => setError(e.message));
  }, []);

  const start = async (profileId: string) => {
    if (creating) return;
    setCreating(profileId);
    try {
      const s = await api.createSession(profileId);
      router.push(`/chat/${s.id}`);
    } catch (e) {
      setError((e as Error).message);
      setCreating(null);
    }
  };

  // 有记录的学段（按课程包里的顺序），当前查看的学段默认取第一个
  const masteryProfiles = (pack?.profiles ?? []).filter((p) => mastery.some((m) => m.profile_id === p.id));
  const currentProfile = masteryProfiles.find((p) => p.id === masteryProfile) ?? masteryProfiles[0] ?? null;
  const currentMastery = currentProfile ? mastery.filter((m) => m.profile_id === currentProfile.id) : [];

  const reset = async () => {
    if (!currentProfile) return;
    if (!window.confirm(`清空「${currentProfile.name}」的学习记录（掌握度和练习事件）？`)) return;
    try {
      await api.resetMastery(currentProfile.id);
      setMastery((ms) => ms.filter((m) => m.profile_id !== currentProfile.id));
      setMasteryProfile(null);
    } catch (e) {
      setError((e as Error).message);
    }
  };

  return (
    <main className="mx-auto flex min-h-dvh w-full max-w-[1160px] flex-col px-6 py-14">
      <header className="mb-12 flex items-center gap-5">
        <Mascot size={64} halo />
        <div>
          <h1 className="text-[34px] font-semibold leading-tight tracking-tight">WickMind</h1>
          <p className="mt-1.5 text-[14.5px] text-muted-foreground">
            {pack?.description ?? "多模态人工智能通识课教学助手"}
          </p>
        </div>
      </header>

      {error && (
        <div className="mb-6 rounded-[var(--radius)] border border-danger/40 bg-danger/5 px-4 py-3 text-sm text-danger">
          连接后端失败：{error}
          <span className="ml-2 text-muted-foreground">（请确认 FastAPI 已在 8000 端口运行）</span>
        </div>
      )}

      <section>
        <SectionTitle title="你是哪个学段的同学？" hint="选一个，小灯会换一副表情和你打招呼" />
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
          {pack?.profiles.map((p) => (
            <ProfileCard key={p.id} profile={p} creating={creating === p.id} disabled={!!creating} onClick={() => start(p.id)} />
          ))}
          {!pack && !error && Array.from({ length: 4 }).map((_, i) => <div key={i} className="h-[120px] rounded-[20px] shimmer" />)}
        </div>
      </section>

      <div className="mt-12 grid gap-8 lg:grid-cols-[minmax(0,1.35fr)_minmax(0,1fr)]">
        <section>
          <SectionTitle title="继续上次的学习" hint={sessions.length ? `最近 ${Math.min(sessions.length, 8)} 个会话` : "还没有会话"} />
          {sessions.length > 0 ? (
            <ul className="divide-y overflow-hidden rounded-[var(--radius)] border bg-card shadow-card">
              {sessions.slice(0, 8).map((s) => {
                const profile = pack?.profiles.find((p) => p.id === s.profile_id);
                return (
                  <li key={s.id}>
                    <button
                      onClick={() => router.push(`/chat/${s.id}`)}
                      className="group flex w-full items-center gap-3 px-4 py-3 text-left text-[14.5px] transition-colors hover:bg-glow-soft/60"
                    >
                      <Mascot theme={profile?.theme} size={24} />
                      <span className="min-w-0 flex-1 truncate">{s.title || "刚打过招呼，还没开始聊"}</span>
                      <span className="shrink-0 text-xs text-muted-foreground">
                        {profile?.name} · {formatTime(s.updated_at)}
                      </span>
                      <ChevronRight className="size-4 shrink-0 text-muted-foreground transition-transform group-hover:translate-x-0.5" />
                    </button>
                  </li>
                );
              })}
            </ul>
          ) : (
            <p className="rounded-[var(--radius)] border border-dashed px-4 py-6 text-center text-sm text-muted-foreground">
              选一个学段开始，之后可以从这里接着学。
            </p>
          )}
        </section>

        <section>
          <div className="mb-3 flex items-baseline gap-3">
            <h2 className="text-[17px] font-semibold">我的学习记录</h2>
            <span className="text-[13px] text-muted-foreground">知识点掌握度</span>
            <span className="flex-1" />
            {currentProfile && (
              <button onClick={reset} className="inline-flex items-center gap-1 text-[12.5px] text-muted-foreground hover:text-foreground">
                <Eraser className="size-3.5" aria-hidden />
                重置{masteryProfiles.length > 1 ? currentProfile.name : ""}记录
              </button>
            )}
          </div>
          {currentProfile ? (
            <>
              {masteryProfiles.length > 1 && (
                <div className="mb-2.5 flex flex-wrap gap-1.5" role="tablist" aria-label="按学段查看">
                  {masteryProfiles.map((p) => {
                    const on = p.id === currentProfile.id;
                    return (
                      <button
                        key={p.id}
                        role="tab"
                        aria-selected={on}
                        data-theme={p.theme}
                        onClick={() => setMasteryProfile(p.id)}
                        className={cn(
                          "rounded-full border px-3 py-1 text-[12.5px] transition-colors",
                          on ? "border-primary bg-primary-soft text-primary-deep" : "text-muted-foreground hover:bg-muted hover:text-foreground",
                        )}
                      >
                        {p.name}
                      </button>
                    );
                  })}
                </div>
              )}
              <MasteryPanel mastery={currentMastery} />
              <Suggestion mastery={currentMastery} />
            </>
          ) : (
            <p className="rounded-[var(--radius)] border border-dashed px-4 py-6 text-center text-sm text-muted-foreground">
              做完练习或编程题，这里会记录每个知识点的掌握情况。
            </p>
          )}
        </section>
      </div>
    </main>
  );
}

function SectionTitle({ title, hint }: { title: string; hint?: string }) {
  return (
    <div className="mb-3 flex items-baseline gap-3">
      <h2 className="text-[17px] font-semibold">{title}</h2>
      {hint && <span className="text-[13px] text-muted-foreground">{hint}</span>}
    </div>
  );
}

/** 学段卡：吉祥物 52 + 名称 / 年龄段 + 箭头；底部三点色板（primary / soft / glow）+ 开放模态胶囊 */
function ProfileCard({
  profile,
  creating,
  disabled,
  onClick,
}: {
  profile: Profile;
  creating: boolean;
  disabled: boolean;
  onClick: () => void;
}) {
  return (
    <button
      onClick={onClick}
      disabled={disabled}
      data-theme={profile.theme}
      className={cn(
        "group flex flex-col gap-3 rounded-[calc(var(--radius)+4px)] border bg-card p-4 text-left shadow-card transition-all",
        "hover:-translate-y-0.5 hover:border-primary hover:ring-[3px] hover:ring-primary-soft",
        "focus-visible:border-primary focus-visible:outline-none focus-visible:ring-[3px] focus-visible:ring-primary-soft",
        "disabled:pointer-events-none disabled:opacity-60",
      )}
    >
      <span className="flex items-center gap-3">
        <Mascot theme={profile.theme} size={52} halo />
        <span className="min-w-0 flex-1">
          <span className="block text-[18px] font-semibold leading-tight">{profile.name}</span>
          <span className="mt-1 block text-[12.5px] leading-snug text-muted-foreground">{profile.audience}</span>
        </span>
        {creating ? (
          <Loader2 className="size-5 animate-spin text-primary" aria-hidden />
        ) : (
          <ArrowRight className="size-5 text-muted-foreground transition-all group-hover:translate-x-0.5 group-hover:text-primary" aria-hidden />
        )}
      </span>
      <span className="flex items-center gap-2">
        <span className="flex shrink-0 items-center gap-1.5">
          <i className="size-3.5 rounded-full bg-primary" aria-hidden />
          <i className="size-3.5 rounded-full border bg-primary-soft" aria-hidden />
          <i className="size-3.5 rounded-full bg-glow" aria-hidden />
        </span>
        <span className="flex flex-1 flex-wrap justify-end gap-1">
          {profile.modalities
            .filter((m) => MODALITY_LABEL[m])
            .map((m) => (
              <span key={m} className="whitespace-nowrap rounded-full bg-muted px-1.5 py-px text-[11px] text-foreground-2">
                {MODALITY_LABEL[m]}
              </span>
            ))}
        </span>
      </span>
    </button>
  );
}

function scoreTone(pct: number) {
  return pct >= 60 ? "bg-success" : pct >= 50 ? "bg-warn" : "bg-danger";
}

/** 掌握度条：8px，≥60 success / 50～59 warn / <50 danger；分值 mono 加粗；底部图例 */
function MasteryPanel({ mastery }: { mastery: Mastery[] }) {
  return (
    <div className="rounded-[var(--radius)] border bg-card px-5 py-2 shadow-card">
      <ul className="divide-y">
        {mastery.map((m) => {
          const pct = Math.round(m.score * 100);
          return (
            <li key={m.topic_id} className="flex items-center gap-4 py-3 text-[14px]">
              <span className="w-[8.5em] shrink-0 truncate">{m.title || m.topic_id}</span>
              <div className="h-2 flex-1 overflow-hidden rounded-full bg-muted" aria-hidden>
                <div className={cn("h-full rounded-full", scoreTone(pct))} style={{ width: `${Math.max(4, pct)}%` }} />
              </div>
              <span className="w-[7.5em] shrink-0 text-right text-[12.5px] text-muted-foreground">
                <b className="font-mono text-[14px] font-semibold text-foreground">{pct}</b> · 练过 {m.attempts} 次
              </span>
            </li>
          );
        })}
      </ul>
      <div className="flex flex-wrap gap-x-4 gap-y-1 border-t py-2.5 text-[12px] text-muted-foreground">
        <Legend tone="bg-success" text="已掌握 ≥60" />
        <Legend tone="bg-warn" text="接近 50～59" />
        <Legend tone="bg-danger" text="薄弱 <50" />
      </div>
    </div>
  );
}

function Legend({ tone, text }: { tone: string; text: string }) {
  return (
    <span className="inline-flex items-center gap-1.5">
      <i className={cn("size-2 rounded-sm", tone)} aria-hidden />
      {text}
    </span>
  );
}

/** 小灯的建议：最薄弱的知识点先巩固到 60 分；都过线了就往下学 */
function Suggestion({ mastery }: { mastery: Mastery[] }) {
  const weak = [...mastery].filter((m) => m.score < 0.6).sort((a, b) => a.score - b.score)[0];
  const strong = [...mastery].filter((m) => m.score >= 0.6).sort((a, b) => b.updated_at.localeCompare(a.updated_at))[0];
  return (
    <div className="mt-3 flex items-start gap-2 rounded-[calc(var(--radius)*0.8)] bg-glow-soft px-4 py-2.5 text-[13.5px] leading-6 text-foreground">
      <Lightbulb className="mt-1 size-4 shrink-0 text-glow-deep" aria-hidden />
      <span>
        <span className="text-foreground-2">小灯的建议：</span>
        {weak ? (
          <>
            先把<b className="font-semibold">{weak.title || weak.topic_id}</b>巩固到 60 分
            {strong ? "，再顺着已经掌握的往下学。" : "。"}
          </>
        ) : (
          <>练过的都掌握得不错，去看看新的知识点吧。</>
        )}
      </span>
    </div>
  );
}

function formatTime(iso: string) {
  const d = new Date(iso);
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${d.getMonth() + 1}/${d.getDate()} ${pad(d.getHours())}:${pad(d.getMinutes())}`;
}
