"use client";

// 首页：上方"小灯头像 · 课程名" + 时段问候（衬线 42）→ 待做作业（登录的学生且有作业才渲染，方案 §8.3）
// → "按路线上课"三卡（继续上课 / 下一节 / 该复习了，来自 /api/learner/overview；某卡为 null 不渲染，全空整段不渲染）
// → 两行大输入框 → 固定 4 条示例（2×2，点了直接发、不消失）。
// 发送流程：新建自由会话 → 首条消息连同会话 id 塞进 sessions.pending → 跳会话页，由 chat store 核对 id 后消费并发出。

import { useEffect, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { ArrowRight, ChevronRight, MessageCircleQuestion } from "lucide-react";
import type { OverviewCard, StudentAssignment } from "@/lib/api";
import { Composer } from "@/components/chat/composer";
import { AssistantAvatar } from "@/components/mascot";
import { Ring, pct } from "@/components/ring";
import { openLesson } from "@/lib/lesson";
import { CHAT_EXAMPLES, exampleIcon } from "@/lib/theme";
import { KIND_LABEL, STATUS_LABEL, dueText, shortDateTime, useAssignments } from "@/store/assignments";
import { useAuth } from "@/store/auth";
import { useOverview } from "@/store/overview";
import { useCurrentProfile, useProfile } from "@/store/profile";
import { useSessions } from "@/store/sessions";
import { cn } from "@/lib/utils";

function greet(d = new Date()) {
  const h = d.getHours();
  return h < 5 ? "晚上好" : h < 11 ? "早上好" : h < 13 ? "中午好" : h < 18 ? "下午好" : "晚上好";
}

/** 课程包没配 composer_hint（或旧后端）时的首页输入框提示 */
const DEFAULT_HINT = "随便问点什么，或者说“演示一下 / 考考我 / 来道编程题”";

const CARD_META = {
  continue: { label: "继续上课", action: "接着上" },
  next: { label: "下一节", action: "开始这一节" },
  review: { label: "该复习了", action: "复习一下" },
} as const;

export default function Home() {
  const router = useRouter();
  const profile = useCurrentProfile();
  const packError = useProfile((s) => s.error);
  const courseName = useProfile((s) => s.pack?.name ?? null);
  const create = useSessions((s) => s.create);
  const setPending = useSessions((s) => s.setPending);
  const overview = useOverview((s) => (s.profileId === profile?.id ? s.data : null));
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [hello, setHello] = useState(greet);
  const user = useAuth((s) => s.user);
  const assignments = useAssignments((s) => s.list);
  const loadAssignments = useAssignments((s) => s.load);

  // 回到首页时重新拉一次（刚做完的作业要变成"已完成"）
  useEffect(() => {
    if (user) void loadAssignments(true);
  }, [user, loadAssignments]);

  // 问候按本地时段；放进 effect 里避免 SSR / 浏览器时区不一致
  useEffect(() => setHello(greet()), []);

  const start = async (text: string, opts?: { voice?: boolean }) => {
    if (!profile || busy) return;
    setBusy(true);
    setError(null);
    try {
      const s = await create(profile.id);
      setPending(s.id, text, opts);
      router.push(`/chat/${s.id}`);
    } catch (e) {
      setError((e as Error).message);
      setBusy(false);
    }
  };

  // 固定 4 条示例（lib/theme.ts）；命中某个开放模态的示例句用该模态图标，其余用问答图标
  const examples = CHAT_EXAMPLES.slice(0, 4).map((text) => ({ text, icon: exampleIcon(text, profile?.modalities) ?? MessageCircleQuestion }));

  const cards = overview
    ? (["continue", "next", "review"] as const).flatMap((k) => (overview.cards[k] ? [{ kind: k, card: overview.cards[k]! }] : []))
    : [];

  return (
    <main className="flex min-h-0 flex-1 justify-center overflow-y-auto px-12 pb-10 pt-[76px]">
      <div className="flex w-[780px] max-w-full flex-col gap-[30px]">
        <div className="flex flex-col gap-3">
          <div className="flex items-center gap-2.5 text-[14px] text-muted-foreground">
            <AssistantAvatar size={28} />
            <span>小灯{courseName ? ` · ${courseName}` : ""}</span>
          </div>
          <h1 className="font-serif text-[42px] font-bold leading-[1.3]" suppressHydrationWarning>
            {hello}，今天从哪儿学起？
          </h1>
        </div>

        {(error || packError) && (
          <p className="rounded-xl border border-danger/30 bg-danger-soft px-4 py-3 text-sm text-danger">
            {packError ? `连接后端失败：${packError}（请确认 FastAPI 已在 8000 端口运行）` : `开始对话失败：${error}`}
          </p>
        )}

        {user && assignments && assignments.length > 0 && profile && (
          <section className="flex flex-col gap-3" aria-label="待做作业">
            <div className="flex items-baseline gap-2.5">
              <h2 className="font-serif text-[18px] font-semibold">待做作业</h2>
              <span className="text-[13px] text-muted-foreground">
                {user.class?.name ? `${user.class.name} · ` : ""}
                {(() => {
                  const open = assignments.filter((a) => a.status !== "done" && a.status !== "late").length;
                  return open ? `还有 ${open} 项没完成` : "都完成了";
                })()}
              </span>
            </div>
            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
              {assignments.map((a) => (
                <AssignmentCard
                  key={a.id}
                  a={a}
                  onOpen={() => void openLesson(router, { profileId: profile.id, topicId: a.topic.id, sessionId: a.session_id })}
                />
              ))}
            </div>
          </section>
        )}

        {cards.length > 0 && profile && (
          <section className="flex flex-col gap-3">
            <div className="flex items-baseline gap-2.5">
              <h2 className="font-serif text-[18px] font-semibold">按路线上课</h2>
              <span className="text-[13px] text-muted-foreground">小灯按你的学习记录排好了</span>
              <span className="flex-1" />
              <Link href="/map" className="flex items-center gap-1 text-[13.5px] font-semibold text-primary-deep hover:underline">
                学习地图
                <ChevronRight className="size-4" aria-hidden />
              </Link>
            </div>
            <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
              {cards.map(({ kind, card }) => (
                <LessonCard
                  key={kind}
                  label={CARD_META[kind].label}
                  action={CARD_META[kind].action}
                  card={card}
                  notStarted={kind === "next" && !card.mastery}
                  onOpen={() => void openLesson(router, { profileId: profile.id, topicId: card.topic.id, sessionId: card.session_id })}
                />
              ))}
            </div>
          </section>
        )}

        <div>
          <Composer
            variant="home"
            autoFocus
            sessionId={null}
            disabled={!profile || busy}
            voice={!!profile?.modalities.includes("voice")}
            placeholder={profile?.composer_hint || DEFAULT_HINT}
            onSend={(t, o) => void start(t, o)}
          />
        </div>

        <div className="-mt-2.5 grid grid-cols-1 gap-2.5 sm:grid-cols-2">
          {examples.map(({ text, icon: Icon }) => (
            <button
              key={text}
              type="button"
              disabled={!profile || busy}
              onClick={() => void start(text)}
              className="flex min-h-[52px] items-center gap-3 rounded-xl border px-3.5 py-2 text-left text-[14.5px] leading-[1.5] text-foreground-2 transition-colors hover:border-primary/50 hover:bg-card hover:text-foreground disabled:opacity-60"
            >
              <Icon className="size-[18px] shrink-0 text-muted-foreground" aria-hidden />
              <span className="flex-1">{text}</span>
            </button>
          ))}
        </div>
      </div>
    </main>
  );
}

function LessonCard({
  label,
  action,
  card,
  notStarted,
  onOpen,
}: {
  label: string;
  action: string;
  card: OverviewCard;
  notStarted: boolean;
  onOpen: () => void;
}) {
  return (
    <button
      type="button"
      onClick={onOpen}
      className="flex flex-col gap-3 rounded-2xl border bg-card p-[18px] text-left transition-colors hover:border-primary/50"
    >
      <div className="flex items-center gap-3">
        <Ring value={card.mastery} size={40} stroke={4} dashedWhenEmpty />
        <div className="flex flex-col">
          <span className="text-[12.5px] font-semibold tracking-[0.04em] text-muted-foreground">{label}</span>
          <span className="font-mono text-[13px] text-foreground-2">{notStarted ? "未开始" : pct(card.mastery)}</span>
        </div>
      </div>
      <div className="flex flex-col gap-1">
        <span className="flex items-baseline gap-2">
          <span className="font-mono text-[13px] text-primary-deep">{card.topic.number}</span>
          <span className="font-serif text-[18px] font-semibold leading-[1.45]">{card.topic.title}</span>
        </span>
        {card.detail && <span className="text-[13.5px] leading-[1.6] text-muted-foreground">{card.detail}</span>}
      </div>
      <span className="mt-auto flex items-center gap-1.5 text-[14px] font-semibold text-primary-deep">
        {action}
        <ArrowRight className="size-4" aria-hidden />
      </span>
    </button>
  );
}

/** 作业卡：预习 / 作业徽标 + 截止 → 节号 + 标题 → 要求步骤小圆点（完成实心）+ 状态 */
function AssignmentCard({ a, onOpen }: { a: StudentAssignment; onOpen: () => void }) {
  const finished = a.status === "done" || a.status === "late";
  const due = finished ? null : dueText(a.due_at);
  const urgent = !finished && (a.status === "overdue" || due === "今天截止" || due === "明天截止");
  const left = a.required_steps.filter((s) => !s.done);
  return (
    <button
      type="button"
      onClick={onOpen}
      title={a.note || undefined}
      className={cn(
        "flex flex-col gap-2.5 rounded-2xl border bg-card px-[18px] py-4 text-left transition-colors hover:border-primary/50",
        finished && "opacity-75",
      )}
    >
      <div className="flex items-center gap-2 text-[12.5px]">
        <span
          className={cn(
            "rounded-[6px] px-1.5 py-px font-semibold",
            a.kind === "preview" ? "bg-glow-soft text-glow-deep" : "bg-primary-soft text-primary-deep",
          )}
        >
          {KIND_LABEL[a.kind] ?? "作业"}
        </span>
        <span className="font-mono text-muted-foreground" title={a.due_at ? `截止 ${shortDateTime(a.due_at)}` : undefined}>
          {a.due_at ? `截止 ${shortDateTime(a.due_at)}` : "不设截止"}
        </span>
        <span className="flex-1" />
        {due && due !== "不设截止" && (
          <span className={cn("font-semibold", urgent ? "text-danger" : "text-foreground-2")}>{due}</span>
        )}
      </div>
      <span className="flex items-baseline gap-2">
        <span className="font-mono text-[13px] text-primary-deep">{a.topic.number}</span>
        <span className="font-serif text-[18px] font-semibold leading-[1.45]">{a.topic.title}</span>
      </span>
      <div className="flex items-center gap-3">
        <span className="flex items-center gap-1.5" aria-label={`要求步骤：${a.required_steps.map((s) => `${s.label}${s.done ? "（已完成）" : ""}`).join("、")}`}>
          {a.required_steps.map((s) => (
            <span key={s.id} className="flex items-center gap-1 text-[12.5px] text-foreground-2" title={`${s.label}${s.done ? " · 已完成" : ""}`}>
              <span className={cn("size-2 rounded-full border-[1.5px] border-primary", s.done && "bg-primary")} aria-hidden />
              {s.label}
            </span>
          ))}
        </span>
        <span className="flex-1" />
        <span
          className={cn(
            "shrink-0 text-[13px] font-semibold",
            a.status === "done" && "text-success",
            a.status === "late" && "text-warn",
            a.status === "overdue" && "text-danger",
            a.status === "in_progress" && "text-primary-deep",
            a.status === "not_started" && "text-muted-foreground",
          )}
        >
          {finished ? STATUS_LABEL[a.status] : left.length && a.status !== "not_started" ? `还差 ${left.length} 步` : STATUS_LABEL[a.status]}
        </span>
      </div>
    </button>
  );
}
