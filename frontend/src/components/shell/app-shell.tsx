"use client";

// 应用外壳：左侧 272px 侧边栏 + 右侧主区。`data-theme` 挂在外壳根上，固定为课程包唯一 profile 的主题
// （globals.css 只有一套主色，写在 :root；这个属性只做标记）。
// 登录 / 注册页不带侧边栏（纸面卡片居中），也是唯一可能"未登录"的页面：其它页面没有 Cookie 由 middleware 跳 /login，
// Cookie 失效由接口 401 钩子（lib/api.ts）跳 /login。Ctrl K = 新对话（回首页并聚焦输入框）。

import { useEffect } from "react";
import { usePathname, useRouter } from "next/navigation";
import { PanelLeftOpen } from "lucide-react";
import { useAuth } from "@/store/auth";
import { useOverview } from "@/store/overview";
import { packTheme, useProfile } from "@/store/profile";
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
  const user = useAuth((s) => s.user);

  const bare = pathname === "/login" || pathname === "/register";

  useEffect(() => {
    hydrate();
    // 课程包匿名可读（登录页也要显示主题）；登录态与会话列表只在需要登录的页面上拉
    void loadPack();
    if (bare) return;
    void refreshAuth();
    void loadSessions();
    // 只在首次挂载时按入口页决定；从登录页登录后是整页跳转，会重新挂载
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [hydrate, loadPack, loadSessions, refreshAuth]);

  useEffect(() => {
    if (profileId && user) void loadOverview(profileId);
  }, [profileId, user, loadOverview]);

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

  const theme = packTheme(pack);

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
