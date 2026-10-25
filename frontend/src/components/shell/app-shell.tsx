"use client";

// 应用外壳（方格纸）：根上 24px 点阵 + 顶栏 56（components/shell/top-bar.tsx），没有左侧边栏、没有会话列表。
// 不带外壳的页面：/login、/register（居中白面板），以及课堂前端的 /live、/teacher/live（全屏投影 / 手机答题 / 浮窗，自己排版）。
// 登录跳转仍由 middleware（没有 Cookie）与 lib/api.ts 的 401 钩子（Cookie 失效）负责。
// 老师打开学生首页 "/" 时送去老师的课程目录 /teacher。

import { useEffect } from "react";
import { usePathname, useRouter } from "next/navigation";
import { useAuth } from "@/store/auth";
import { useProfile } from "@/store/profile";
import { useTeacher } from "@/store/teacher";
import { BottomNav, TopBar } from "./top-bar";

const AUTH_PAGES = new Set(["/login", "/register"]);

/** 课堂前端（另一组人做）的页面：不套顶栏 */
function isLivePage(path: string) {
  return path === "/live" || path.startsWith("/live/") || path === "/teacher/live" || path.startsWith("/teacher/live/");
}

export function AppShell({ children }: { children: React.ReactNode }) {
  const pathname = usePathname() || "/";
  const router = useRouter();
  const loadPack = useProfile((s) => s.load);
  const refreshAuth = useAuth((s) => s.refresh);
  const user = useAuth((s) => s.user);
  const loadClasses = useTeacher((s) => s.load);

  const authPage = AUTH_PAGES.has(pathname);
  const bare = authPage || isLivePage(pathname);

  useEffect(() => {
    // 课程包匿名可读（登录页也要显示课程名）；登录 / 注册页与课堂页（/live、/teacher/live、/teacher/live/pip）
    // 只加载课程包，不拉登录态、班级这类外壳数据（课堂页自己管自己的请求）
    void loadPack();
    if (bare) return;
    void refreshAuth();
    // 只在首次挂载时按入口页决定；从登录页登录后是整页跳转，会重新挂载
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [loadPack, refreshAuth]);

  // 老师：顶栏要显示当前班级名
  useEffect(() => {
    if (!bare && user?.role === "teacher") void loadClasses();
  }, [bare, user?.role, loadClasses]);

  // 老师没有学生首页
  useEffect(() => {
    if (user?.role === "teacher" && pathname === "/") router.replace("/teacher");
  }, [user?.role, pathname, router]);

  if (bare) {
    return <div className="flex min-h-dvh flex-col bg-bg text-ink">{children}</div>;
  }

  return (
    <div className="paper-grid flex min-h-dvh flex-col text-ink print:bg-white print:bg-none">
      <TopBar />
      <div className="flex min-w-0 flex-1 flex-col pb-16 md:pb-0 print:pb-0">{children}</div>
      <BottomNav />
    </div>
  );
}
