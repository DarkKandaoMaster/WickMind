"use client";

// 应用外壳：左侧 280px 常驻侧边栏 + 右侧主区。`data-theme` 挂在外壳根上——
// 首页用当前学段的主题色，会话页用**该会话自己的** profile 主题（历史回放才正确）。

import { useEffect } from "react";
import { usePathname } from "next/navigation";
import { PanelLeftOpen } from "lucide-react";
import { useChat } from "@/store/chat";
import { useProfile } from "@/store/profile";
import { useSessions } from "@/store/sessions";
import { useShell } from "@/store/shell";
import { Sidebar } from "./sidebar";

export function AppShell({ children }: { children: React.ReactNode }) {
  const pathname = usePathname();
  const collapsed = useShell((s) => s.collapsed);
  const hydrate = useShell((s) => s.hydrate);
  const toggle = useShell((s) => s.toggle);

  const pack = useProfile((s) => s.pack);
  const profileId = useProfile((s) => s.profileId);
  const loadPack = useProfile((s) => s.load);
  const loadSessions = useSessions((s) => s.load);
  const sessionProfileId = useChat((s) => s.session?.profile_id ?? null);
  const items = useSessions((s) => s.items);

  useEffect(() => {
    hydrate();
    void loadPack();
    void loadSessions();
  }, [hydrate, loadPack, loadSessions]);

  // 会话页：先看 chat store 里已加载的会话，没加载完就用列表里的摘要兜底
  const chatId = pathname?.startsWith("/chat/") ? pathname.slice("/chat/".length) : null;
  const shownProfileId = chatId
    ? sessionProfileId ?? items.find((s) => s.id === chatId)?.profile_id ?? profileId
    : profileId;
  const theme = pack?.profiles.find((p) => p.id === shownProfileId)?.theme;

  return (
    <div data-theme={theme} className="flex h-dvh overflow-hidden bg-background text-foreground">
      {!collapsed && <Sidebar />}
      <div className="relative flex min-w-0 flex-1 flex-col">
        {collapsed && (
          <button
            type="button"
            onClick={toggle}
            aria-label="展开侧边栏"
            title="展开侧边栏"
            className="absolute left-3 top-[11px] z-30 flex size-7 items-center justify-center rounded-md text-muted-foreground transition-colors hover:bg-muted hover:text-foreground"
          >
            <PanelLeftOpen className="size-[17px]" aria-hidden />
          </button>
        )}
        {children}
      </div>
    </div>
  );
}
