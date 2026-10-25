"use client";

// 自由提问（/chat/<id>，首页"问小灯"进来；不在顶栏导航里）：
// - 上课会话（绑了知识点）一律送去节页 /course/<topic>（节页右侧的问小灯就是这个会话）；
// - 自由提问：没有产物时整页一栏问小灯（居中 760）；有产物（演示 / 练习 / 编程 / 讲义）时左边主栏放产物、右边 380 问小灯。

import { use, useEffect, useMemo, useState } from "react";
import { useRouter } from "next/navigation";
import type { Artifact } from "@/lib/api";
import { LampPanel } from "@/components/lamp/lamp-panel";
import { ChatArtifactFrame } from "@/components/workspace/artifact-frame";
import { ErrorLine, Skeleton } from "@/components/ui-kit";
import { MODALITY_META, modalityOf } from "@/lib/theme";
import { activeArtifactOf, useChat } from "@/store/chat";
import { cn } from "@/lib/utils";

export default function ChatPage({ params }: { params: Promise<{ sessionId: string }> }) {
  const { sessionId } = use(params);
  const router = useRouter();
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
    <div className={cn("flex flex-1 items-start gap-6 p-4 md:p-6", !wide && "justify-center")}>
      {wide && (
        <main className="flex min-w-0 flex-1 flex-col gap-3">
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
          {shown && !generating ? (
            <ChatArtifactFrame key={shown.id} artifact={shown} />
          ) : (
            <section className="panel flex flex-col gap-3 p-5" aria-busy>
              <span className="text-[13px] text-ink-2">{status?.text || "小灯正在准备…"}</span>
              <Skeleton className="h-[420px]" />
            </section>
          )}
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
          placeholder="问一个数据结构的问题，或者贴一段代码"
          hint="小灯的回答带教材页码出处；想系统学，点回答下面的“去上这一节”。"
          className={wide ? "h-[520px] lg:h-[calc(100dvh-96px)]" : "h-[calc(100dvh-140px)] min-h-[480px] md:h-[calc(100dvh-104px)]"}
          onOpenArtifact={(a) => setActiveArtifact(a.id)}
          emptyText="问点什么吧，比如“二叉树的先序遍历怎么写”。"
        />
      </div>
    </div>
  );
}
