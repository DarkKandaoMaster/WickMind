"use client";

// 自由提问（/chat/<id>，首页"问小灯"进来；不在顶栏导航里）：
// - 上课会话（绑了知识点）一律送去节页 /course/<topic>（节页右侧的问小灯就是这个会话）；
// - 自由提问：没有产物时整页一栏问小灯（居中 760）；有产物（演示 / 练习 / 编程 / 讲义）时左边主栏放产物、右边 380 问小灯
//   （< 1024 改纵向：产物在上、问小灯在下）。看过的产物 iframe 切走不卸载（useKeptFrames + hidden），生成中等待条放产物上方。

import { use, useEffect, useMemo, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import type { Artifact } from "@/lib/api";
import { LampPanel } from "@/components/lamp/lamp-panel";
import { ChatArtifactFrame, useKeptFrames, useRevealOnce } from "@/components/workspace/artifact-frame";
import { ErrorLine, Skeleton } from "@/components/ui-kit";
import { MODALITY_META, modalityOf } from "@/lib/theme";
import { activeArtifactOf, useChat } from "@/store/chat";
import { cn } from "@/lib/utils";
import { useLearning } from "@/store/learning";

/** 讲解动画 iframe 高度：至多 640、不超过可视区（扣掉顶栏 56、上下边距、产物面板头、可能有的产物切换行），至少 480 */
const ANIMATION_HEIGHT = "max(480px, min(640px, calc(100dvh - 190px)))";

export default function ChatPage({ params }: { params: Promise<{ sessionId: string }> }) {
  const { sessionId } = use(params);
  const router = useRouter();
  const example = useLearning((st) => st.profile?.examples?.[0] ?? null);
  const session = useChat((s) => s.session);
  const lesson = useChat((s) => s.lesson);
  const artifacts = useChat((s) => s.artifacts);
  const activeArtifactId = useChat((s) => s.activeArtifactId);
  const setActiveArtifact = useChat((s) => s.setActiveArtifact);
  const workspaceState = useChat((s) => s.workspaceState);
  const status = useChat((s) => s.status);
  const load = useChat((s) => s.load);
  const [loadError, setLoadError] = useState<string | null>(null);

  useEffect(() => {
    setLoadError(null);
    load(sessionId).catch((e: Error) => setLoadError(e.message));
  }, [sessionId, load]);

  const ready = session?.id === sessionId;
  const topicId = ready ? (session.topic?.id ?? session.topic_id ?? lesson?.topic?.id ?? null) : null;
  useEffect(() => {
    if (topicId) router.replace(`/course/${topicId}`);
  }, [topicId, router]);

  const shown: Artifact | null = useMemo(() => activeArtifactOf(artifacts, activeArtifactId), [artifacts, activeArtifactId]);
  const generating = !!status && !status.failed && !!status.text;
  const wide = ready && !topicId && (artifacts.length > 0 || generating);
  const kept = useKeptFrames(wide && shown ? shown.id : null, artifacts.map((a) => a.id));
  // 讲解动画控件条在 iframe 底部：高度不超过可视区（ANIMATION_HEIGHT），第一次露面没整个落在视口里就滚过去（每个产物一次）
  const shownFrameRef = useRef<HTMLDivElement>(null);
  useRevealOnce(shownFrameRef, wide && shown && !generating && kept.has(shown.id) && modalityOf(shown) === "animation" ? shown.id : null);
  const st = shown ? workspaceState[shown.id] : null;
  const context = shown ? `《${shown.title}》${st?.summary ? ` · ${st.summary}` : ""}` : "自由提问";

  if (loadError) {
    return (
      <main className="flex flex-1 items-start justify-center p-6">
        <div className="w-[520px] max-w-full">
          <ErrorLine>这个对话打不开：{loadError}</ErrorLine>
        </div>
      </main>
    );
  }
  if (topicId) {
    return <main className="flex flex-1 items-center justify-center p-6 text-[13px] text-ink-2">正在打开这一节…</main>;
  }

  return (
    // < 1024 纵向（产物在上、问小灯在下），≥ 1024 才左右两栏
    <div
      className={cn(
        "flex flex-1 flex-col gap-6 p-4 md:p-6 lg:flex-row lg:items-start",
        wide ? "items-stretch" : "items-center lg:justify-center",
      )}
    >
      {wide && (
        <main className="flex min-w-0 flex-col gap-3 lg:flex-1">
          {artifacts.length > 1 && (
            <div className="flex flex-wrap gap-1.5" role="tablist" aria-label="本次对话的产物">
              {artifacts.map((a) => {
                const on = a.id === shown?.id;
                return (
                  <button
                    key={a.id}
                    type="button"
                    role="tab"
                    aria-selected={on}
                    onClick={() => setActiveArtifact(a.id)}
                    className={cn("chip cursor-pointer border-0", on ? "bg-ink text-white" : "chip-line")}
                  >
                    {MODALITY_META[modalityOf(a)].label} · {a.title}
                  </button>
                );
              })}
            </div>
          )}
          {generating &&
            (shown ? (
              // 已经有产物：等待条放上方，不顶掉正在看的产物
              <section className="panel px-5 py-3 text-[13px] text-ink-2" aria-busy>
                {status?.text || "小灯正在准备…"}
              </section>
            ) : (
              <section className="panel flex flex-col gap-3 p-5" aria-busy>
                <span className="text-[13px] text-ink-2">{status?.text || "小灯正在准备…"}</span>
                <Skeleton className="h-[420px]" />
              </section>
            ))}
          {/* 看过的产物都挂着、非当前的 hidden：切产物不重建 iframe，代码 / 做题进度保留 */}
          {artifacts
            .filter((a) => kept.has(a.id))
            .map((a) => (
              <div key={a.id} hidden={a.id !== shown?.id} ref={a.id === shown?.id ? shownFrameRef : undefined}>
                <ChatArtifactFrame
                  artifact={a}
                  active={a.id === shown?.id}
                  height={modalityOf(a) === "animation" ? ANIMATION_HEIGHT : undefined}
                />
              </div>
            ))}
        </main>
      )}
      <div
        className={cn(
          "w-full shrink-0",
          wide ? "lg:sticky lg:top-[72px] lg:w-[380px]" : "max-w-[760px]",
        )}
      >
        <LampPanel
          variant={wide ? "aside" : "page"}
          context={context}
          hint="小灯的回答带教材出处；想系统学，点回答下面的“去上这一节”。"
          className={wide ? "h-[520px] lg:h-[calc(100dvh-96px)]" : "h-[calc(100dvh-140px)] min-h-[480px] md:h-[calc(100dvh-104px)]"}
          onOpenArtifact={(a) => setActiveArtifact(a.id)}
          emptyText={example ? `问点什么吧，比如“${example}”。` : "问点什么吧。"}
        />
      </div>
    </div>
  );
}
