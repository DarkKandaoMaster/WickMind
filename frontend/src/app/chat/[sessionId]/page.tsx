"use client";

// 会话页主区：76 顶栏（自由提问 / 上课两种）+ 对话栏 + 工作区（桌上一张纸）。
// 有工作区时对话栏固定 470；自由提问且没有产物时整个工作区不渲染，对话栏居中 720。
// 上课会话（session.topic 非空）对话栏顶部多一条"本节"步骤条，工作区始终在（没有产物时是空纸面）。

import { use, useCallback, useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { Composer } from "@/components/chat/composer";
import { MessageList } from "@/components/chat/message-list";
import { WorkspaceContextLine } from "@/components/chat/workspace-context-line";
import { FreeHeader, LessonHeader, StepBar } from "@/components/lesson/lesson-header";
import { WorkspacePanel, showsSkeleton } from "@/components/workspace/workspace-panel";
import { openLesson } from "@/lib/lesson";
import { activeArtifactOf, useChat } from "@/store/chat";
import { useShell } from "@/store/shell";
import { cn } from "@/lib/utils";

export default function ChatPage({ params }: { params: Promise<{ sessionId: string }> }) {
  const { sessionId } = use(params);
  const router = useRouter();
  const {
    profile,
    session,
    messages,
    lesson,
    streamingId,
    status,
    error,
    artifacts,
    activeArtifactId,
    progress,
    workspaceState,
    load,
    send,
    stop,
    setActiveArtifact,
    setProgress,
    setWorkspaceState,
    reportWidgetEvent,
  } = useChat();
  const [loadError, setLoadError] = useState<string | null>(null);
  const sidebarCollapsed = useShell((s) => s.collapsed);

  useEffect(() => {
    setLoadError(null); // 换会话要把上一个会话的加载错误清掉
    load(sessionId).catch((e: Error) => setLoadError(e.message));
  }, [sessionId, load]);

  const ready = session?.id === sessionId;
  const topic = ready ? (session.topic ?? lesson?.topic ?? null) : null;
  const isLesson = !!topic;
  const steps = lesson?.steps ?? (isLesson ? (profile?.lesson_steps ?? []) : []);
  const skeleton = showsSkeleton(status);
  const withWorkspace = ready && (isLesson || artifacts.length > 0 || skeleton);
  // 纸面上正显示的产物（生成中画骨架时不算）：输入框上方"正在看"那一行
  const shownArtifact = withWorkspace && !skeleton ? activeArtifactOf(artifacts, activeArtifactId) : null;
  const lastUserText = [...messages].reverse().find((m) => m.role === "user")?.content ?? null;

  // 等待超时 / 失败：再试一次 = 停掉当前流、重发上一句；换个方式讲 = 让模型改用文字
  const stopThenSend = useCallback(
    (text: string) => {
      stop();
      const t0 = Date.now();
      const tick = () => {
        if (!useChat.getState().streamingId || Date.now() - t0 > 1500) send(text);
        else setTimeout(tick, 30);
      };
      setTimeout(tick, 30);
    },
    [stop, send],
  );
  const retry = useCallback(() => lastUserText && stopThenSend(lastUserText), [lastUserText, stopThenSend]);
  const alternative = useCallback(() => stopThenSend("刚才那个没做出来，换个方式用文字给我讲讲吧。"), [stopThenSend]);
  const goLesson = useCallback(
    (topicId: string, existing?: string | null) => {
      if (!session) return;
      void openLesson(router, { profileId: session.profile_id, topicId, sessionId: existing });
    },
    [router, session],
  );

  return (
    <>
      {topic ? (
        <LessonHeader topic={topic} lesson={lesson} indent={sidebarCollapsed} onNext={(id) => goLesson(id)} />
      ) : (
        <FreeHeader title={(ready && session.title) || "新对话"} profileName={profile?.name} indent={sidebarCollapsed} />
      )}

      <div className="flex min-h-0 flex-1">
        {/* 对话栏 */}
        <section
          className={cn(
            "flex min-w-0 flex-col bg-background",
            withWorkspace ? "w-full shrink-0 border-r md:w-[470px]" : "flex-1 items-center",
          )}
        >
          {isLesson && steps.length > 0 && <StepBar steps={steps} />}
          <div className={cn("flex min-h-0 w-full flex-1 flex-col", !withWorkspace && "max-w-[764px]")}>
            <div className={cn("min-h-0 flex-1 overflow-y-auto", withWorkspace ? "px-[30px]" : "px-[22px]")}>
              {loadError ? (
                <p className="py-6 text-sm text-danger">加载会话失败：{loadError}</p>
              ) : ready ? (
                <MessageList
                  messages={messages}
                  streamingId={streamingId}
                  status={status}
                  theme={profile?.theme}
                  profileId={profile?.id}
                  profileName={profile?.name}
                  lesson={lesson}
                  activeArtifactId={activeArtifactId}
                  onOpenArtifact={setActiveArtifact}
                  onRetry={retry}
                  onAlternative={alternative}
                  onOpenLesson={goLesson}
                  onPracticeAgain={() => void send("再练一次")}
                />
              ) : (
                <div className="flex flex-col gap-4 pt-7">
                  <div className="h-16 w-2/3 rounded-2xl shimmer" />
                  <div className="h-10 w-1/3 self-end rounded-2xl shimmer" />
                </div>
              )}
            </div>
            {error && (
              <p title={error} className="px-[22px] pb-1.5 text-center text-[13px] text-danger">
                出错了，请再试一次。
              </p>
            )}
            {shownArtifact && <WorkspaceContextLine artifact={shownArtifact} state={workspaceState[shownArtifact.id]} />}
            <Composer
              sessionId={sessionId}
              disabled={!ready}
              streaming={!!streamingId}
              voiceFirst={!!profile?.voice_first && profile.modalities.includes("voice")}
              profileId={profile?.id}
              placeholder="继续问小灯…"
              onSend={(t, o) => send(t, o)}
              onStop={stop}
            />
          </div>
        </section>

        {/* 工作区：桌上一张纸 */}
        {withWorkspace && (
          <div className="hidden min-w-0 flex-1 md:flex">
            <WorkspacePanel
              artifacts={artifacts}
              activeId={activeArtifactId}
              theme={profile?.theme}
              status={status}
              lessonSteps={isLesson ? steps : null}
              progress={progress}
              onSelect={setActiveArtifact}
              onProgress={setProgress}
              onWidgetEvent={reportWidgetEvent}
              onState={setWorkspaceState}
            />
          </div>
        )}
      </div>
    </>
  );
}
