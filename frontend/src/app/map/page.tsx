"use client";

// 学习地图（/map）：标题 + 摘要 + 右侧学段分段控件（只切换查看，不改全局学段）；
// 章卡两栏瀑布（CSS columns）：章号 + 衬线章名 + 章进度细条；节行 42 高：节号 + 掌握度环 + 名称 + 右侧状态（六种）。
// 右栏 300：小灯的建议（3 条）/ 最近的学习（3 条）/ 导出学习报告（/report）/ 重置本学段记录 · 按学段分开保存。点任一节 = 进入该节的上课会话。
// 后端 /api/learner/map 未就绪（404）时，用 syllabus + mastery 拼一份简化地图（只有 已掌握 / 学习中 / 可以开始 三种状态）。

import { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { Check, ChevronRight, Clapperboard, FileText, Gamepad2, RotateCcw } from "lucide-react";
import { api, type LearnerMap, type MapChapter, type MapTopic, type MapSuggestion, type Pack } from "@/lib/api";
import { AssistantAvatar } from "@/components/mascot";
import { Ring, pct } from "@/components/ring";
import { openLesson, relativeDay } from "@/lib/lesson";
import { useOverview } from "@/store/overview";
import { useProfile } from "@/store/profile";
import { cn } from "@/lib/utils";

/** 接口没上线时的简化地图 */
async function fallbackMap(pack: Pack, profileId: string): Promise<LearnerMap> {
  const [chapters, mastery] = await Promise.all([api.syllabus(profileId), api.mastery(profileId).catch(() => [])]);
  const score = new Map(mastery.map((m) => [m.topic_id, m]));
  const out: MapChapter[] = chapters
    .filter((c) => c.topics.length > 0)
    .map((c, ci) => {
      const topics: MapTopic[] = c.topics.map((t, ti) => {
        const m = score.get(t.id);
        const v = m?.score ?? 0;
        return {
          id: t.id,
          number: `${ci + 1}.${ti + 1}`,
          title: t.title,
          mastery: v,
          attempts: m?.attempts ?? 0,
          status: v >= 0.6 ? "mastered" : v > 0 || (m?.attempts ?? 0) > 0 ? "learning" : "ready",
          prereq_hint: null,
          session_id: null,
          last_seen_at: m?.updated_at ?? null,
        };
      });
      return { id: c.id, index: ci + 1, title: c.title, progress: topics.reduce((n, t) => n + t.mastery, 0) / topics.length, topics };
    });
  const all = out.flatMap((c) => c.topics);
  return {
    profile_id: profileId,
    course_title: pack.name,
    totals: {
      chapters: out.length,
      topics: all.length,
      mastered: all.filter((t) => t.status === "mastered").length,
      learning: all.filter((t) => t.status === "learning").length,
    },
    chapters: out,
    suggestions: [],
    recent: [],
  };
}

export default function MapPage() {
  const router = useRouter();
  const pack = useProfile((s) => s.pack);
  const currentId = useProfile((s) => s.profileId);
  const reloadOverview = useOverview((s) => s.load);
  const [viewId, setViewId] = useState<string | null>(null);
  const [data, setData] = useState<LearnerMap | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [confirmReset, setConfirmReset] = useState(false);

  const view = pack?.profiles.find((p) => p.id === (viewId ?? currentId)) ?? null;

  const reload = useCallback(async () => {
    if (!pack || !view) return;
    setError(null);
    try {
      setData(await api.getLessonMap(view.id));
    } catch {
      try {
        setData(await fallbackMap(pack, view.id));
      } catch (e) {
        setData(null);
        setError((e as Error).message);
      }
    }
  }, [pack, view]);

  useEffect(() => {
    setData(null);
    void reload();
  }, [reload]);

  const open = (topicId: string, sessionId?: string | null) => {
    if (view) void openLesson(router, { profileId: view.id, topicId, sessionId });
  };

  const reset = async () => {
    if (!view) return;
    if (!confirmReset) {
      setConfirmReset(true);
      return;
    }
    setConfirmReset(false);
    try {
      await api.resetMastery(view.id);
      await reload();
      if (view.id === currentId) void reloadOverview(view.id, true);
    } catch {
      /* 重置失败：保持原样 */
    }
  };

  const t = data?.totals;
  return (
    <main data-theme={view?.theme} className="flex min-h-0 flex-1 flex-col overflow-y-auto">
      <header className="flex shrink-0 flex-wrap items-end gap-6 px-12 pb-[22px] pt-[34px]">
        <div className="flex min-w-0 flex-1 flex-col gap-2">
          <h1 className="font-serif text-[34px] font-bold leading-tight">学习地图</h1>
          <p className="text-[14.5px] text-muted-foreground">
            {t
              ? `${data.course_title} · ${t.chapters} 章 ${t.topics} 节 · 已掌握 ${t.mastered} 节，学习中 ${t.learning} 节`
              : error
                ? `地图加载失败：${error}`
                : "正在展开地图…"}
          </p>
        </div>
        {pack && pack.profiles.length > 1 && (
          <div role="group" aria-label="查看哪个学段的地图" className="flex gap-0.5 rounded-full bg-desk p-1">
            {pack.profiles.map((p) => {
              const on = p.id === view?.id;
              return (
                <button
                  key={p.id}
                  type="button"
                  aria-pressed={on}
                  onClick={() => {
                    setViewId(p.id);
                    setConfirmReset(false);
                  }}
                  className={cn(
                    "h-[34px] rounded-full px-3.5 text-[13.5px] transition-colors",
                    on ? "bg-card font-semibold text-foreground shadow-[0_1px_3px_rgba(80,55,20,0.12)]" : "text-foreground-2 hover:text-foreground",
                  )}
                >
                  {p.name}
                </button>
              );
            })}
          </div>
        )}
      </header>

      <div className="flex flex-1 flex-col gap-7 px-12 pb-7 lg:flex-row">
        <div className="min-w-0 flex-1 gap-3.5 [column-gap:14px] md:columns-2">
          {data
            ? data.chapters.map((c) => <ChapterCard key={c.id} chapter={c} onOpen={open} />)
            : [0, 1, 2, 3].map((i) => <div key={i} className="mb-3.5 h-44 break-inside-avoid rounded-2xl shimmer" />)}
        </div>

        <aside className="flex w-full shrink-0 flex-col gap-[22px] lg:w-[300px]">
          {data && data.suggestions.length > 0 && (
            <div className="flex flex-col gap-2.5 rounded-[18px] bg-glow-soft p-[18px]">
              <div className="flex items-center gap-2.5">
                <AssistantAvatar theme={view?.theme} size={28} />
                <span className="font-serif text-[17px] font-semibold">小灯的建议</span>
              </div>
              {data.suggestions.slice(0, 3).map((s) => (
                <SuggestionRow key={`${s.kind}-${s.topic.id}`} s={s} onOpen={() => open(s.topic.id, s.session_id)} />
              ))}
            </div>
          )}

          {data && data.recent.length > 0 && (
            <div className="flex flex-col gap-3 px-1">
              <span className="text-[12.5px] font-semibold tracking-[0.06em] text-muted-foreground">最近的学习</span>
              {data.recent.slice(0, 3).map((r, i) => (
                <div key={i} className="flex items-baseline gap-2.5 text-[14px] leading-[1.6]">
                  <span className="w-[42px] shrink-0 font-mono text-[12px] text-muted-foreground">{relativeDay(r.at)}</span>
                  <div className="flex min-w-0 flex-col">
                    <span className="truncate">
                      {r.topic ? `${r.topic.number} ${r.topic.title}` : ""}
                      {r.label ? ` · ${r.label}` : ""}
                    </span>
                    {r.detail && <span className="text-[12.5px] text-muted-foreground">{r.detail}</span>}
                  </div>
                </div>
              ))}
            </div>
          )}

          <div className="flex-1" />
          {view && (
            <Link
              href={`/report?profile=${encodeURIComponent(view.id)}`}
              className="flex items-center gap-3 rounded-xl border bg-card py-3 pl-3.5 pr-3 transition-colors hover:border-primary/50"
            >
              <FileText className="size-[18px] shrink-0 text-foreground-2" aria-hidden />
              <span className="flex min-w-0 flex-1 flex-col">
                <span className="text-[14.5px] font-medium leading-[1.5]">导出学习报告</span>
                <span className="text-[12.5px] text-muted-foreground">一页 A4，给家长或老师看</span>
              </span>
              <ChevronRight className="size-4 shrink-0 text-muted-foreground" aria-hidden />
            </Link>
          )}
          <div className="flex items-center gap-2 px-1 text-[13px] text-muted-foreground">
            <button type="button" onClick={() => void reset()} className="flex items-center gap-1.5 text-danger transition-opacity hover:opacity-80">
              <RotateCcw className="size-3.5" aria-hidden />
              {confirmReset ? "确定清空？再点一次" : "重置本学段记录"}
            </button>
            <span className="flex-1" />
            <span>按学段分开保存</span>
          </div>
        </aside>
      </div>
    </main>
  );
}

function ChapterCard({ chapter, onOpen }: { chapter: MapChapter; onOpen: (topicId: string, sessionId?: string | null) => void }) {
  return (
    <section className="mb-3.5 flex break-inside-avoid flex-col gap-1 rounded-2xl border bg-card px-3 pb-2.5 pt-3.5">
      <div className="flex items-baseline gap-2.5 px-2 pb-1.5">
        <span className="shrink-0 font-mono text-[12.5px] text-muted-foreground">第 {chapter.index} 章</span>
        <h2 className="min-w-0 flex-1 truncate font-serif text-[17px] font-semibold">{chapter.title}</h2>
        <span className="h-1 w-14 shrink-0 self-center overflow-hidden rounded-full bg-border" title={`本章进度 ${pct(chapter.progress)}`}>
          <span className="block h-1 bg-primary" style={{ width: pct(chapter.progress) }} />
        </span>
      </div>
      {chapter.topics.map((t) => (
        <TopicRow key={t.id} topic={t} onOpen={() => onOpen(t.id, t.session_id)} />
      ))}
    </section>
  );
}

function TopicRow({ topic: t, onOpen }: { topic: MapTopic; onOpen: () => void }) {
  const current = t.status === "current";
  return (
    <button
      type="button"
      onClick={onOpen}
      title={`${t.number} ${t.title} · 掌握度 ${pct(t.mastery)}`}
      className={cn(
        "flex h-[42px] w-full items-center gap-2.5 rounded-[10px] px-2 text-left transition-colors",
        current ? "bg-primary-soft" : "hover:bg-muted",
      )}
    >
      <span className="w-[26px] shrink-0 font-mono text-[12.5px] text-muted-foreground">{t.number}</span>
      <Ring value={t.mastery} size={18} stroke={3} />
      <span
        className={cn(
          "min-w-0 flex-1 truncate text-[15px]",
          current && "font-semibold",
          t.status === "blocked" && "text-muted-foreground",
        )}
      >
        {t.title}
      </span>
      <TopicStatusTag topic={t} />
    </button>
  );
}

function TopicStatusTag({ topic: t }: { topic: MapTopic }) {
  switch (t.status) {
    case "mastered":
      return (
        <span className="flex shrink-0 items-center gap-1 text-[12.5px] font-semibold text-success">
          <Check className="size-3.5" aria-hidden />
          已掌握
        </span>
      );
    case "current":
      return <span className="ink-button flex h-[30px] shrink-0 items-center rounded-[9px] px-3 text-[13px] font-semibold">继续上课</span>;
    case "next":
      return (
        <span className="flex h-[30px] shrink-0 items-center rounded-[9px] bg-primary-soft px-3 text-[13px] font-semibold text-primary-deep">
          下一节 · 开始
        </span>
      );
    case "learning":
      return <span className="shrink-0 font-mono text-[12.5px] text-primary-deep">{pct(t.mastery)}</span>;
    case "blocked":
      return (
        <span className="shrink-0 text-[12.5px] text-muted-foreground">
          建议先学 <span className="font-mono">{t.prereq_hint}</span>
        </span>
      );
    default:
      return <span className="shrink-0 text-[12.5px] text-muted-foreground">可以开始</span>;
  }
}

function SuggestionRow({ s, onOpen }: { s: MapSuggestion; onOpen: () => void }) {
  const Icon = s.kind === "review" ? RotateCcw : s.kind === "next" ? Clapperboard : Gamepad2;
  return (
    <button
      type="button"
      onClick={onOpen}
      className="flex items-center gap-3 rounded-xl border bg-card py-3 pl-3.5 pr-3 text-left transition-colors hover:border-primary/50"
    >
      <Icon className="size-[18px] shrink-0 text-primary-deep" aria-hidden />
      <span className="flex min-w-0 flex-1 flex-col">
        <span className="text-[14.5px] font-medium leading-[1.5]">
          <span className="pr-1.5 font-mono text-[12.5px] text-primary-deep">{s.topic.number}</span>
          {s.title}
        </span>
        {s.detail && <span className="text-[12.5px] text-muted-foreground">{s.detail}</span>}
      </span>
      <ChevronRight className="size-4 shrink-0 text-muted-foreground" aria-hidden />
    </button>
  );
}
