"use client";

// 学生首页（StudentHome.dc.html）：课堂进行中时最上面一条琥珀横幅"老师正在上课 · 进入课堂"（→ /live）
// → 问候 + 日期 + "问小灯"（新开一个自由提问）→ 待做作业卡（类型芯片 / 截止 / 还剩几天 / 步骤方块 / 剩下什么 / 继续做）
// → 当前这一章的节表（老师开放的节；没开放的收成一行"还有 n 节老师还没开放"）→ 最近（学习记录）+ 小灯的建议（墨色卡）。
// 老师打开 "/" 时外壳会送去 /teacher。

import { useEffect, useMemo, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { api, type StudentAssignment } from "@/lib/api";
import { CheckMark, LampCard, LockIcon, SectionHead, Skeleton, StepBars, StepSquares } from "@/components/ui-kit";
import { Mascot } from "@/components/mascot";
import { displayName } from "@/components/shell/account-menu";
import { recentTime } from "@/lib/lesson";
import { dueText, shortDateTime, useAssignments } from "@/store/assignments";
import { useAuth } from "@/store/auth";
import { MASTERED, flatTopics, isOpen, mapTopic, useCourse } from "@/store/course";
import { useProfile } from "@/store/profile";
import { useSessions } from "@/store/sessions";

function greet(d = new Date()) {
  const h = d.getHours();
  return h < 5 ? "晚上好" : h < 11 ? "早上好" : h < 13 ? "中午好" : h < 18 ? "下午好" : "晚上好";
}

function today(d = new Date()) {
  return `${d.getMonth() + 1} 月 ${d.getDate()} 日 周${"日一二三四五六"[d.getDay()]}`;
}

const finished = (a: StudentAssignment) => a.status === "done" || a.status === "late";

export default function Home() {
  const router = useRouter();
  const user = useAuth((s) => s.user);
  const profileId = useProfile((s) => s.profileId);
  const assignments = useAssignments((s) => s.list);
  const loadAssignments = useAssignments((s) => s.load);
  const chapters = useCourse((s) => s.chapters);
  const map = useCourse((s) => s.map);
  const loadCourse = useCourse((s) => s.load);
  const loadMap = useCourse((s) => s.loadMap);
  const [hello, setHello] = useState("你好");
  const [date, setDate] = useState("");
  const [live, setLive] = useState<{ id: string; title: string } | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    setHello(greet());
    setDate(today());
  }, []);

  useEffect(() => {
    if (!user || user.role === "teacher") return;
    void loadAssignments(true);
    void loadCourse();
    void loadMap(true);
  }, [user, loadAssignments, loadCourse, loadMap]);

  // 课堂横幅：进页面问一次，之后每 30 s 问一次（接口没有 / 出错 = 没在上课；不记在线心跳）
  useEffect(() => {
    if (!user || user.role === "teacher") return;
    let alive = true;
    const ask = () =>
      api
        .liveCurrent({ heartbeat: false }) // 只看有没有课，停在首页不算"在线"
        .then((r) => alive && setLive(r.live ?? null))
        .catch(() => alive && setLive(null));
    void ask();
    const t = window.setInterval(ask, 30_000);
    return () => {
      alive = false;
      window.clearInterval(t);
    };
  }, [user]);

  const todo = (assignments ?? []).filter((a) => !finished(a));
  const all = useMemo(() => flatTopics(chapters), [chapters]);

  // 首页显示哪一章：最近一份没做完的作业所在章 → 最近学过的那一章 → 第一章有开放节、还没学完的章
  const chapter = useMemo(() => {
    if (!chapters) return null;
    const byTopic = (id?: string | null) => all.find((x) => x.topic.id === id) ?? null;
    const hit = byTopic(todo[0]?.topic.id) ?? byTopic(map?.recent.find((r) => r.topic)?.topic?.id);
    if (hit) return hit;
    const ch = chapters.findIndex((c) => c.topics.some((t) => isOpen(t) && (mapTopic(map, t.id)?.mastery ?? 0) < MASTERED));
    const i = ch >= 0 ? ch : 0;
    return chapters[i] ? { chapter: chapters[i], chapterNo: chapters[i].number ?? i + 1, topic: chapters[i].topics[0] } : null;
  }, [chapters, all, todo, map]);

  const askLamp = async () => {
    if (!profileId || busy) return;
    setBusy(true);
    try {
      const s = await useSessions.getState().create(profileId);
      router.push(`/chat/${s.id}`);
    } catch {
      setBusy(false);
    }
  };

  const suggestion = map?.suggestions[0] ?? null;
  const recent = (map?.recent ?? []).slice(0, 4);
  const name = displayName(user);

  return (
    <div className="flex flex-1 justify-center p-4 md:p-6">
      <main className="flex min-w-0 max-w-[1120px] flex-1 flex-col gap-6 md:gap-7">
        {live && (
          <Link
            href="/live"
            className="flex flex-wrap items-center gap-3 rounded-lg bg-amber-soft px-4 py-3 text-[14px] text-amber-deep no-underline hover:text-amber-deep"
          >
            <span className="size-2 shrink-0 rounded-full bg-amber" aria-hidden />
            <span className="font-bold">老师正在上课</span>
            {live.title && <span className="min-w-0 truncate">· {live.title}</span>}
            <span className="ml-auto font-medium">进入课堂 ›</span>
          </Link>
        )}

        <div className="flex flex-wrap items-end gap-4">
          <div className="flex flex-col gap-1.5">
            <h1 className="m-0 text-[24px] font-bold tracking-[-0.01em] md:text-[30px]" suppressHydrationWarning>
              {hello}
              {name ? `，${name}` : ""}
            </h1>
            <div className="text-[13px] text-ink-2 md:text-[14px]">{date}</div>
          </div>
          <button type="button" className="btn ml-auto" onClick={() => void askLamp()} disabled={busy || !profileId}>
            <Mascot size={18} />
            问小灯
          </button>
        </div>

        <section aria-labelledby="todo-title" className="flex flex-col gap-3">
          <SectionHead id="todo-title" title="待做作业" count={assignments ? todo.length : undefined} />
          {assignments === null ? (
            <Skeleton className="h-40" />
          ) : todo.length === 0 ? (
            <div className="panel px-5 py-4 text-[14px] text-ink-2">现在没有要做的作业。老师布置了会出现在这里。</div>
          ) : (
            <div className="grid gap-4 [grid-template-columns:repeat(auto-fit,minmax(min(360px,100%),1fr))]">
              {todo.map((a) => (
                <AssignmentCard key={a.id} a={a} />
              ))}
            </div>
          )}
        </section>

        {chapter && (
          <section aria-labelledby="chapter-title" className="flex flex-col gap-3">
            <SectionHead
              id="chapter-title"
              title={`第 ${chapter.chapterNo} 章 ${chapter.chapter.title}`}
              count={`开放 ${chapter.chapter.topics.filter(isOpen).length} / ${chapter.chapter.topics.length} 节 · 学完 ${
                chapter.chapter.topics.filter((t) => (mapTopic(map, t.id)?.mastery ?? 0) >= MASTERED).length
              } 节`}
              aside={
                <Link href="/course" className="text-[13px] font-medium no-underline">
                  看全部 {chapters?.length ?? ""} 章 ›
                </Link>
              }
            />
            <div className="panel overflow-hidden">
              <ul className="m-0 list-none p-0 text-[14px]">
                {chapter.chapter.topics.filter(isOpen).map((t) => {
                  const m = mapTopic(map, t.id);
                  const mastered = (m?.mastery ?? 0) >= MASTERED;
                  const hw = todo.find((a) => a.topic.id === t.id);
                  return (
                    <li key={t.id} className="border-b border-line-soft">
                      <Link
                        href={`/course/${t.id}`}
                        className="grid min-h-[46px] grid-cols-[44px_1fr_auto] items-center gap-2 px-4 py-2 no-underline hover:bg-[#fbfcfd] md:grid-cols-[56px_1fr_120px]"
                      >
                        <span className="font-mono text-ink-2">{t.number}</span>
                        <span className="flex min-w-0 flex-wrap items-center gap-2">
                          <span className="font-medium">{t.title}</span>
                          {hw && <span className="chip chip-amber">{hw.kind === "preview" ? "预习" : "作业"}</span>}
                          {t.optional && <span className="text-[12px] text-ink-2">选学</span>}
                        </span>
                        <span className="flex items-center justify-end gap-1.5 text-[13px] text-ink-2">
                          {mastered ? (
                            <>
                              <CheckMark />
                              已学完
                            </>
                          ) : m && m.attempts > 0 ? (
                            <span className="font-mono">{Math.round(m.mastery * 100)}%</span>
                          ) : (
                            "开始"
                          )}
                        </span>
                      </Link>
                    </li>
                  );
                })}
                {chapter.chapter.topics.some((t) => !isOpen(t)) && (
                  <li className="flex min-h-[42px] items-center gap-2 px-4 text-[13px] text-ink-2">
                    <LockIcon />
                    还有 {chapter.chapter.topics.filter((t) => !isOpen(t)).length} 节老师还没开放
                  </li>
                )}
              </ul>
            </div>
          </section>
        )}

        <div className="grid gap-4 [grid-template-columns:repeat(auto-fit,minmax(min(320px,100%),1fr))]">
          <section aria-labelledby="recent-title" className="panel flex flex-col gap-3 px-5 py-[18px]">
            <h2 id="recent-title" className="m-0 text-[14px] font-bold">
              最近
            </h2>
            {recent.length === 0 ? (
              <p className="m-0 text-[13px] text-ink-2">还没有学习记录。从上面任意一节开始吧。</p>
            ) : (
              <ol className="m-0 flex list-none flex-col p-0 text-[14px]">
                {recent.map((r, i) => (
                  <li key={i} className="grid grid-cols-[88px_12px_1fr] items-center gap-2.5 border-b border-line-soft py-2 last:border-b-0">
                    <span className="font-mono text-[12px] text-ink-2">{recentTime(r.at)}</span>
                    <span
                      className={i === 0 ? "size-2 rounded-full bg-amber" : "box-border size-2 rounded-full border-[1.5px] border-ink-2"}
                      aria-hidden
                    />
                    <span className="min-w-0 truncate">
                      {r.label}
                      {r.topic ? ` ${r.topic.number}` : ""}
                      {r.detail && <span className="text-ink-2"> · {r.detail}</span>}
                    </span>
                  </li>
                ))}
              </ol>
            )}
            <Link href="/progress" className="self-start text-[13px] text-ink-2 no-underline">
              全部记录在“我的进度” ›
            </Link>
          </section>

          {suggestion ? (
            <LampCard
              title="小灯"
              actions={
                <>
                  <Link href={`/course/${suggestion.topic.id}`} className="btn btn-amber btn-sm no-underline">
                    去看 {suggestion.topic.number}
                  </Link>
                  <Link href={`/course/${suggestion.topic.id}`} className="btn btn-ghost-dark btn-sm no-underline">
                    {suggestion.title}
                  </Link>
                </>
              }
            >
              <p className="m-0 text-[14px] leading-[1.7]">
                {suggestion.topic.number} {suggestion.topic.title}：{suggestion.detail}
              </p>
            </LampCard>
          ) : (
            <LampCard title="小灯">
              <p className="m-0 text-[14px] leading-[1.7]">学了一节、做过练习以后，我会在这里告诉你下一步该看哪里。</p>
            </LampCard>
          )}
        </div>
      </main>
    </div>
  );
}

function AssignmentCard({ a }: { a: StudentAssignment }) {
  const done = a.required_steps.filter((s) => s.done).length;
  const total = a.required_steps.length;
  const left = a.required_steps.filter((s) => !s.done).map((s) => s.label);
  const due = dueText(a.due_at);
  const urgent = due === "今天截止" || due === "明天截止" || due.startsWith("还剩") || due === "已逾期";
  return (
    <article className="panel flex flex-col gap-3 px-5 py-[18px]">
      <div className="flex flex-wrap items-center gap-2.5">
        <span className={a.kind === "preview" ? "chip chip-amber" : "chip"}>{a.kind === "preview" ? "课前预习" : "课后作业"}</span>
        <span className="ml-auto flex items-center gap-2 text-[12px]">
          {a.due_at && <span className="font-mono text-ink-2">截止 {shortDateTime(a.due_at)}</span>}
          {a.due_at && urgent && <span className="font-medium text-amber-deep">{due}</span>}
        </span>
      </div>
      <h3 className="m-0 text-[16px] font-bold">{a.title}</h3>
      <div className="flex items-center gap-3">
        <span className="hidden md:block">
          <StepSquares done={done} total={total} />
        </span>
        <span className="md:hidden">
          <StepBars done={done} total={total} />
        </span>
        <span className="font-mono text-[12px] text-ink-2">
          {done} / {total} 步
        </span>
      </div>
      {left.length > 0 && <div className="text-[12px] text-ink-2">剩：{left.join(" · ")}</div>}
      <Link href={`/assignments/${a.id}`} className="btn btn-ink self-start no-underline max-md:w-full max-md:h-12">
        {done > 0 ? "继续做" : "开始"}
      </Link>
    </article>
  );
}
