"use client";

// 首页 = 新对话空态：问候 + 输入框 + 示例句。没有学段卡片墙、没有最近会话、没有掌握度面板——
// 那些都搬到了外壳（侧边栏 / 学习记录抽屉）。
// 发送流程：新建会话 → 把首条消息连同会话 id 塞进 sessions.pending → 跳会话页，由 chat store 核对 id 后消费并发出。

import { useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { MessageCircleQuestion, type LucideIcon } from "lucide-react";
import { Composer } from "@/components/chat/composer";
import { MODALITY_META, workspaceModalities } from "@/lib/theme";
import { useCurrentProfile, useProfile } from "@/store/profile";
import { useSessions } from "@/store/sessions";

/** chat 模态的通用示例句（其余按学段开放的模态从 MODALITY_META.examples 取） */
const CHAT_EXAMPLE = "用一个身边的例子讲讲什么是人工智能";

function greet(d = new Date()) {
  const h = d.getHours();
  return h < 5 ? "晚上好" : h < 11 ? "早上好" : h < 13 ? "中午好" : h < 18 ? "下午好" : "晚上好";
}

export default function Home() {
  const router = useRouter();
  const profile = useCurrentProfile();
  const packError = useProfile((s) => s.error);
  const create = useSessions((s) => s.create);
  const setPending = useSessions((s) => s.setPending);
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

  const modalities = workspaceModalities(profile?.modalities);
  const verbs = ["讲解", ...modalities.map((m) => MODALITY_META[m].verb)].slice(0, 4);
  // 每种模态先各出一句，还有位置再补第二句，最多 6 条
  const examples: { text: string; icon: LucideIcon }[] = [
    { text: CHAT_EXAMPLE, icon: MessageCircleQuestion },
    ...modalities.map((m) => ({ text: MODALITY_META[m].examples[0], icon: MODALITY_META[m].icon })),
    ...modalities.map((m) => ({ text: MODALITY_META[m].examples[1], icon: MODALITY_META[m].icon })),
  ]
    .filter((e) => !!e.text)
    .slice(0, 6);

  return (
    <main className="flex min-h-0 flex-1 items-center justify-center overflow-y-auto px-6">
      <div className="w-[720px] max-w-full py-10">
        <h1 className="text-[28px] font-semibold leading-[1.4]" suppressHydrationWarning>
          {hello}，想学点什么？
        </h1>
        <p className="mt-2 text-[15px] leading-[1.6] text-muted-foreground">我是小灯，可以{verbs.join("、")}。</p>

        {(error || packError) && (
          <p className="mt-4 rounded-lg border border-danger/40 bg-danger/5 px-4 py-3 text-sm text-danger">
            {packError ? `连接后端失败：${packError}（请确认 FastAPI 已在 8000 端口运行）` : `开始对话失败：${error}`}
          </p>
        )}

        <div className="mt-[26px]">
          <Composer
            variant="home"
            autoFocus
            sessionId={null}
            disabled={!profile || busy}
            voice={profile?.modalities.includes("voice")}
            onSend={(t, o) => void start(t, o)}
          />
        </div>

        <div className="mt-5 grid grid-cols-1 gap-3 sm:grid-cols-2">
          {examples.map(({ text, icon: Icon }) => (
            <button
              key={text}
              type="button"
              disabled={!profile || busy}
              onClick={() => void start(text)}
              className="flex min-h-[56px] items-center gap-2.5 rounded-lg border bg-card px-3.5 py-2.5 text-left transition-colors hover:border-primary hover:bg-primary-soft/40 disabled:opacity-60"
            >
              <Icon className="size-[18px] shrink-0 text-foreground-2" aria-hidden />
              <span className="text-[14px] leading-[1.5]">{text}</span>
            </button>
          ))}
        </div>

        <p className="mt-[18px] text-[12px] leading-[1.6] text-muted-foreground">学段只影响回答的内容和语气，可在左侧随时切换。</p>
      </div>
    </main>
  );
}
