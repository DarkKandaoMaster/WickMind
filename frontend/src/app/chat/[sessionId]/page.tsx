"use client";

import { use, useEffect, useState } from "react";
import Link from "next/link";
import { ChevronLeft, PanelRightClose, PanelRightOpen } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Composer } from "@/components/chat/composer";
import { MessageList } from "@/components/chat/message-list";
import { WorkspacePanel } from "@/components/workspace/workspace-panel";
import { useChat } from "@/store/chat";
import { mascotFor } from "@/lib/theme";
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

  // 有新产物时自动展开工作区
  useEffect(() => {
    if (artifacts.length > 0) setWorkspaceOpen(true);
  }, [artifacts.length]);

  const ready = session?.id === sessionId;
  const mascot = mascotFor(profile?.theme);

  return (
    <div data-theme={profile?.theme} className="flex h-dvh flex-col bg-background">
      <header className="flex h-12 shrink-0 items-center gap-2 border-b px-3">
        <Button variant="ghost" size="icon" aria-label="返回首页" nativeButton={false} render={<Link href="/" />}>
          <ChevronLeft className="size-5" />
        </Button>
        <span className="text-lg">{mascot}</span>
        <span className="font-medium">小灯</span>
        {profile && <span className="text-sm text-muted-foreground">· {profile.name}</span>}
        <span className="flex-1" />
        <Button
          variant="ghost"
          size="icon"
          aria-label={workspaceOpen ? "收起工作区" : "展开工作区"}
          onClick={() => setWorkspaceOpen((v) => !v)}
        >
          {workspaceOpen ? <PanelRightClose className="size-5" /> : <PanelRightOpen className="size-5" />}
        </Button>
      </header>

      <div className="flex min-h-0 flex-1">
        {/* 左：对话流 */}
        <section className="flex min-w-0 flex-1 flex-col">
          <div className="min-h-0 flex-1 overflow-y-auto">
            {loadError ? (
              <p className="p-6 text-sm text-destructive">加载会话失败：{loadError}</p>
            ) : ready ? (
              <MessageList messages={messages} streamingId={streamingId} status={status} mascot={mascot} />
            ) : (
              <p className="p-6 text-sm text-muted-foreground">加载中……</p>
            )}
          </div>
          {error && (
            <p className="mx-auto w-full max-w-3xl px-4 pb-2 text-sm text-destructive">出错了：{error}</p>
          )}
          <Composer disabled={!ready} streaming={!!streamingId} onSend={(t) => send(t)} onStop={stop} />
        </section>

        {/* 右：工作区 */}
        <aside
          className={cn(
            "hidden shrink-0 border-l bg-muted/30 transition-[width] md:block",
            workspaceOpen ? "w-[42%] min-w-[360px]" : "w-0 overflow-hidden border-l-0",
          )}
        >
          <WorkspacePanel
            artifacts={artifacts}
            activeId={activeArtifactId}
            onSelect={setActiveArtifact}
            onWidgetEvent={reportWidgetEvent}
          />
        </aside>
      </div>
    </div>
  );
}
