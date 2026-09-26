"use client";

// 首页 = 新对话：上方"小灯头像 · 当前学段" + 时段问候（衬线 42）→ 两行大输入框 → 固定 4 条示例（2×2，点了直接发、不消失）
// → "按路线上课"三卡（继续上课 / 下一节 / 该复习了，来自 /api/learner/overview；某卡为 null 不渲染，全空整段不渲染）。
// 发送流程：新建自由会话 → 首条消息连同会话 id 塞进 sessions.pending → 跳会话页，由 chat store 核对 id 后消费并发出。

import { useEffect, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { ArrowRight, ChevronRight, MessageCircleQuestion, type LucideIcon } from "lucide-react";
import type { OverviewCard } from "@/lib/api";
import { Composer } from "@/components/chat/composer";
import { AssistantAvatar } from "@/components/mascot";
import { Ring, pct } from "@/components/ring";
import { openLesson } from "@/lib/lesson";
import { CHAT_EXAMPLES, MODALITY_META, workspaceModalities } from "@/lib/theme";
import { useOverview } from "@/store/overview";
import { useCurrentProfile, useProfile } from "@/store/profile";
import { useSessions } from "@/store/sessions";

function greet(d = new Date()) {
  const h = d.getHours();
  return h < 5 ? "晚上好" : h < 11 ? "早上好" : h < 13 ? "中午好" : h < 18 ? "下午好" : "晚上好";
}

/** 课程包没配 composer_hint（或旧后端）时的首页输入框提示 */
const DEFAULT_HINT = "随便问点什么，或者说“做个动画 / 考考我 / 讲个故事”";

const CARD_META = {
  continue: { label: "继续上课", action: "接着上" },
  next: { label: "下一节", action: "开始这一节" },
  review: { label: "该复习了", action: "复习一下" },
} as const;

export default function Home() {
  const router = useRouter();
  const profile = useCurrentProfile();
  const packError = useProfile((s) => s.error);
  const create = useSessions((s) => s.create);
  const setPending = useSessions((s) => s.setPending);
  const overview = useOverview((s) => (s.profileId === profile?.id ? s.data : null));
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [hello, setHello] = useState(greet);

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

  // 固定 4 条：该学段开放的工作区模态各一条，不足用普通问答示例补齐
  const examples: { text: string; icon: LucideIcon }[] = [
    ...workspaceModalities(profile?.modalities).map((m) => ({ text: MODALITY_META[m].examples[0], icon: MODALITY_META[m].icon })),
    ...CHAT_EXAMPLES.map((text) => ({ text, icon: MessageCircleQuestion })),
  ].slice(0, 4);

  const cards = overview
    ? (["continue", "next", "review"] as const).flatMap((k) => (overview.cards[k] ? [{ kind: k, card: overview.cards[k]! }] : []))
    : [];

  return (
    <main className="flex min-h-0 flex-1 justify-center overflow-y-auto px-12 pb-10 pt-[76px]">
      <div className="flex w-[780px] max-w-full flex-col gap-[30px]">
        <div className="flex flex-col gap-3">
          <div className="flex items-center gap-2.5 text-[14px] text-muted-foreground">
            <AssistantAvatar theme={profile?.theme} size={28} />
            <span>小灯{profile ? ` · ${profile.name}` : ""}</span>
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

        <div className="-mt-1.5">
          <Composer
            variant="home"
            autoFocus
            sessionId={null}
            disabled={!profile || busy}
            profileId={profile?.id}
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
