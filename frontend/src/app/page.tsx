"use client";

import { useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { ArrowRight, Loader2 } from "lucide-react";
import { api, type Pack, type SessionSummary } from "@/lib/api";
import { mascotFor } from "@/lib/theme";
import { cn } from "@/lib/utils";

export default function Home() {
  const router = useRouter();
  const [pack, setPack] = useState<Pack | null>(null);
  const [sessions, setSessions] = useState<SessionSummary[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [creating, setCreating] = useState<string | null>(null);

  useEffect(() => {
    Promise.all([api.pack(), api.listSessions()])
      .then(([p, s]) => {
        setPack(p);
        setSessions(s);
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
