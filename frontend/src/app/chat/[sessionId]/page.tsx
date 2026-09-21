"use client";

import { use, useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { ChevronLeft, PanelRightClose, PanelRightOpen } from "lucide-react";
import { Composer } from "@/components/chat/composer";
import { MessageList } from "@/components/chat/message-list";
import { WorkspacePanel } from "@/components/workspace/workspace-panel";
import { Mascot } from "@/components/mascot";
import { useChat } from "@/store/chat";
import { cn } from "@/lib/utils";

export default function ChatPage({ params }: { params: Promise<{ sessionId: string }> }) {
  const { sessionId } = use(params);
  const {
    profile,
    session,
    messages,
    streamingId,
    status,
    error,
    artifacts,
    activeArtifactId,
    load,
    send,
    stop,
    setActiveArtifact,
    reportWidgetEvent,
  } = useChat();
  const [loadError, setLoadError] = useState<string | null>(null);
  const [workspaceOpen, setWorkspaceOpen] = useState(true);

  useEffect(() => {
    load(sessionId).catch((e: Error) => setLoadError(e.message));
  }, [sessionId, load]);

  // 有新产物 / 开始生成时自动展开工作区
  useEffect(() => {
    if (artifacts.length > 0 || status) setWorkspaceOpen(true);
  }, [artifacts.length, status]);

  const ready = session?.id === sessionId;
  const active = artifacts.find((a) => a.id === activeArtifactId);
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
  const openArtifact = useCallback(
    (id: string) => {
      setActiveArtifact(id);
      setWorkspaceOpen(true);
    },
    [setActiveArtifact],
  );

  return (
    <div data-theme={profile?.theme} className="flex h-dvh flex-col bg-background text-foreground">
      <header className="flex h-14 shrink-0 items-center gap-2.5 border-b bg-card px-4">
        <Link
          href="/"
          aria-label="返回首页"
          className="inline-flex size-9 items-center justify-center rounded-[calc(var(--radius)*0.8)] text-foreground-2 hover:bg-muted hover:text-foreground"
        >
          <ChevronLeft className="size-5" />
        </Link>
        <Mascot theme={profile?.theme} size={28} />
        <span className="text-[16px] font-semibold">小灯</span>
        {profile && <span className="text-[13.5px] text-muted-foreground">· {profile.name}</span>}
        <span className="flex-1" />
        {active && <span className="hidden truncate text-[14px] text-foreground-2 md:block">{active.title}</span>}
        <span className="flex-1" />
        <span className="mr-1.5 hidden items-center gap-1.5 text-[12.5px] text-muted-foreground sm:inline-flex">
          <i className={cn("size-[7px] rounded-full", loadError ? "bg-danger" : ready ? "bg-primary" : "bg-warn")} aria-hidden />
          {loadError ? "未连接" : ready ? "已连接" : "连接中"}
        </span>
        <button
          aria-label={workspaceOpen ? "收起工作区" : "展开工作区"}
          onClick={() => setWorkspaceOpen((v) => !v)}
          className="inline-flex size-9 items-center justify-center rounded-[calc(var(--radius)*0.8)] text-foreground-2 hover:bg-muted hover:text-foreground"
        >
          {workspaceOpen ? <PanelRightClose className="size-5" /> : <PanelRightOpen className="size-5" />}
        </button>
      </header>

      <div className="flex min-h-0 flex-1">
        {/* 左：对话流 */}
        <section className="flex min-w-0 flex-1 flex-col">
          <div className="min-h-0 flex-1 overflow-y-auto">
            {loadError ? (
              <p className="p-6 text-sm text-danger">加载会话失败：{loadError}</p>
            ) : ready ? (
              <MessageList
                messages={messages}
                streamingId={streamingId}
                status={status}
                theme={profile?.theme}
                voice={profile?.modalities.includes("voice")}
                profileId={profile?.id}
                activeArtifactId={activeArtifactId}
                onOpenArtifact={openArtifact}
                onRetry={retry}
                onAlternative={alternative}
              />
            ) : (
              <div className="mx-auto flex w-full max-w-[860px] flex-col gap-4 px-4 pt-7">
                <div className="h-16 w-2/3 rounded-[calc(var(--radius)*1.5)] shimmer" />
                <div className="h-10 w-1/3 self-end rounded-[calc(var(--radius)*1.5)] shimmer" />
              </div>
            )}
          </div>
          {error && (
            <p title={error} className="mx-auto w-full max-w-[860px] px-4 pb-1 text-sm text-danger">
              出错了，请再试一次。
            </p>
          )}
          <Composer
            disabled={!ready}
            streaming={!!streamingId}
            voice={profile?.modalities.includes("voice")}
            onSend={(t, o) => send(t, o)}
            onStop={stop}
          />
        </section>

        {/* 右：工作区 */}
        <aside
          className={cn(
            "hidden shrink-0 border-l transition-[width] md:block",
            workspaceOpen ? "w-[42%] min-w-[380px]" : "w-0 overflow-hidden border-l-0",
          )}
        >
          <WorkspacePanel
            artifacts={artifacts}
            activeId={activeArtifactId}
            modalities={profile?.modalities}
            theme={profile?.theme}
            status={status}
            onSelect={setActiveArtifact}
            onExample={(t) => send(t)}
            onWidgetEvent={reportWidgetEvent}
          />
        </aside>
      </div>
    </div>
  );
}
