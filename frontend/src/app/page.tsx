"use client";

import { useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { ArrowRight, Loader2 } from "lucide-react";
import { api, type Mastery, type Pack, type SessionSummary } from "@/lib/api";
import { mascotFor } from "@/lib/theme";
import { cn } from "@/lib/utils";

export default function Home() {
  const router = useRouter();
  const [pack, setPack] = useState<Pack | null>(null);
  const [sessions, setSessions] = useState<SessionSummary[]>([]);
  const [mastery, setMastery] = useState<Mastery[]>([]);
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

  return (
    <main className="mx-auto flex min-h-dvh max-w-4xl flex-col px-6 py-16">
      <header className="mb-12">
        <h1 className="text-3xl font-semibold tracking-tight">WickMind</h1>
        <p className="mt-2 text-muted-foreground">{pack?.description ?? "多模态人工智能通识课教学助手"}</p>
      </header>

      {error && (
        <div className="mb-6 rounded-lg border border-destructive/40 bg-destructive/5 px-4 py-3 text-sm text-destructive">
          连接后端失败：{error}
          <span className="ml-2 text-muted-foreground">（请确认 FastAPI 已在 8000 端口运行）</span>
        </div>
      )}

      <section>
        <h2 className="mb-4 text-sm font-medium text-muted-foreground">你是哪个学段的同学？</h2>
        <div className="grid gap-4 sm:grid-cols-2">
          {pack?.profiles.map((p) => (
            <button
              key={p.id}
              onClick={() => start(p.id)}
              disabled={!!creating}
              data-theme={p.theme}
              className={cn(
                "group flex items-center gap-4 rounded-2xl border bg-card p-5 text-left transition-all",
                "hover:border-primary hover:shadow-md disabled:opacity-60",
              )}
            >
              <span className="flex size-12 shrink-0 items-center justify-center rounded-full bg-primary/10 text-2xl">
                {mascotFor(p.theme)}
              </span>
              <span className="min-w-0 flex-1">
                <span className="block font-medium">{p.name}</span>
                <span className="block text-sm text-muted-foreground">{p.audience}</span>
              </span>
              {creating === p.id ? (
                <Loader2 className="size-5 animate-spin text-primary" />
              ) : (
                <ArrowRight className="size-5 text-muted-foreground transition-transform group-hover:translate-x-1 group-hover:text-primary" />
              )}
            </button>
          ))}
          {!pack && !error && Array.from({ length: 4 }).map((_, i) => <div key={i} className="h-24 animate-pulse rounded-2xl bg-muted" />)}
        </div>
      </section>

      {mastery.length > 0 && (
        <section className="mt-12">
          <h2 className="mb-3 text-sm font-medium text-muted-foreground">我的学习记录（知识点掌握度）</h2>
          <ul className="grid gap-x-8 gap-y-2 rounded-2xl border bg-card px-5 py-4 sm:grid-cols-2">
            {mastery.map((m) => {
              const pct = Math.round(m.score * 100);
              return (
                <li key={m.topic_id} className="text-sm">
                  <div className="flex items-baseline justify-between gap-2">
                    <span className="truncate">{m.title || m.topic_id}</span>
                    <span className="shrink-0 tabular-nums text-muted-foreground">
                      {pct} · 练过 {m.attempts} 次
                    </span>
                  </div>
                  <div className="mt-1 h-1.5 overflow-hidden rounded-full bg-muted" aria-hidden>
                    <div
                      className={cn("h-full rounded-full", pct >= 60 ? "bg-emerald-500" : pct >= 50 ? "bg-amber-400" : "bg-rose-400")}
                      style={{ width: `${Math.max(4, pct)}%` }}
                    />
                  </div>
                </li>
              );
            })}
          </ul>
        </section>
      )}

      {sessions.length > 0 && (
        <section className="mt-12">
          <h2 className="mb-3 text-sm font-medium text-muted-foreground">继续上次的学习</h2>
          <ul className="divide-y rounded-2xl border bg-card">
            {sessions.slice(0, 8).map((s) => {
              const profile = pack?.profiles.find((p) => p.id === s.profile_id);
              return (
                <li key={s.id}>
                  <button
                    onClick={() => router.push(`/chat/${s.id}`)}
                    className="flex w-full items-center gap-3 px-4 py-3 text-left text-sm hover:bg-muted/60"
                  >
                    <span className="text-lg">{mascotFor(profile?.theme)}</span>
                    <span className="min-w-0 flex-1 truncate">{s.title || "未命名会话"}</span>
                    <span className="shrink-0 text-xs text-muted-foreground">
                      {profile?.name} · {new Date(s.updated_at).toLocaleString("zh-CN", { hour12: false })}
                    </span>
                  </button>
                </li>
              );
            })}
          </ul>
        </section>
      )}
    </main>
  );
}
