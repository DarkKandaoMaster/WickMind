"use client";

// 应用外壳：左侧 272px 侧边栏 + 右侧主区。`data-theme` 挂在外壳根上——
// 会话页用**该会话自己的** profile 主题（历史回放才正确），其它页用当前学段。
// 登录 / 注册页不带侧边栏（纸面卡片居中）。Ctrl K = 新对话（回首页并聚焦输入框）。

import { useEffect } from "react";
import { usePathname, useRouter } from "next/navigation";
import { PanelLeftOpen } from "lucide-react";
import { useAuth } from "@/store/auth";
import { useChat } from "@/store/chat";
import { useOverview } from "@/store/overview";
import { useProfile } from "@/store/profile";
import { useSessions } from "@/store/sessions";
import { HOME_INPUT_ID, useShell } from "@/store/shell";
import { Sidebar } from "./sidebar";

export function AppShell({ children }: { children: React.ReactNode }) {
  const pathname = usePathname();
  const router = useRouter();
  const collapsed = useShell((s) => s.collapsed);
  const hydrate = useShell((s) => s.hydrate);
  const toggle = useShell((s) => s.toggle);

  const pack = useProfile((s) => s.pack);
  const profileId = useProfile((s) => s.profileId);
  const loadPack = useProfile((s) => s.load);
  const loadSessions = useSessions((s) => s.load);
  const refreshAuth = useAuth((s) => s.refresh);
  const loadOverview = useOverview((s) => s.load);
  const sessionProfileId = useChat((s) => s.session?.profile_id ?? null);
  const items = useSessions((s) => s.items);

  useEffect(() => {
    hydrate();
    // 先问登录态再拉课程包：登录用户的学段以账号为准
    void refreshAuth().finally(() => void loadPack());
    void loadSessions();
  }, [hydrate, loadPack, loadSessions, refreshAuth]);

  useEffect(() => {
    if (profileId) void loadOverview(profileId);
  }, [profileId, loadOverview]);

  // Ctrl K / ⌘K：新对话
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && !e.shiftKey && !e.altKey && e.key.toLowerCase() === "k") {
        e.preventDefault();
        if (window.location.pathname === "/") document.getElementById(HOME_INPUT_ID)?.focus();
        else router.push("/");
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [router]);

  const bare = pathname === "/login" || pathname === "/register";
  // 会话页：先看 chat store 里已加载的会话，没加载完就用列表里的摘要兜底
  const chatId = pathname?.startsWith("/chat/") ? pathname.slice("/chat/".length) : null;
  const shownProfileId = chatId ? (sessionProfileId ?? items.find((s) => s.id === chatId)?.profile_id ?? profileId) : profileId;
  const theme = pack?.profiles.find((p) => p.id === shownProfileId)?.theme;

  if (bare) {
    return (
      <div data-theme={theme} className="flex min-h-dvh bg-background text-foreground">
        {children}
      </div>
    );
  }

  return (
    <div data-theme={theme} className="flex h-dvh overflow-hidden bg-background text-foreground print:block print:h-auto print:overflow-visible print:bg-white">
      {!collapsed && (
        <div className="contents print:hidden">
          <Sidebar />
        </div>
      )}
      <div className="relative flex min-w-0 flex-1 flex-col print:block">
        {collapsed && (
          <button
            type="button"
            onClick={toggle}
            aria-label="展开侧边栏"
            title="展开侧边栏"
            className="absolute left-3 top-[21px] z-30 flex print:hidden size-[34px] items-center justify-center rounded-[9px] text-muted-foreground transition-colors hover:bg-muted hover:text-foreground"
          >
            <PanelLeftOpen className="size-[18px]" aria-hidden />
          </button>
        )}
        {children}
      </div>
    </div>
  );
}
