"use client";

// 应用外壳（方格纸）：根上 24px 点阵 + 导航（components/shell/top-bar.tsx：桌面是左侧边栏，手机是顶栏 + 底部标签栏），没有会话列表。
// 不带外壳的页面：/login、/register（居中白面板）。
// 登录跳转仍由 middleware（没有 Cookie）与 lib/api.ts 的 401 钩子（Cookie 失效）负责。
// 学习上下文（学段 / 课程包 / 教材，store/learning.ts）在登录态确定后按账号定下来；没选过学段时顶栏弹全屏选择面板。
// 游戏版（施工-游戏 §4.2）：K12 学段（profile.scene_style 有值）的首页 / 目录 / 节页由 components/game/ 整屏接管，不套导航；
// 学段 / 教材切换面板由 GameCatalogHost 挂出来。大学照旧。
// 页面切换淡入：内容区按路径（不含查询串）重挂一次并加 .fade-page（只淡入不位移，免得动画期间 transform 把 fixed 浮钮的定位基准换掉；180ms，系统开了"减少动态效果"时不动）。

import { useEffect } from "react";
import { usePathname } from "next/navigation";
import { useAuth } from "@/store/auth";
import { useCatalog } from "@/store/catalog";
import { useLearning } from "@/store/learning";
import { BottomNav, TopBar } from "./top-bar";
import { useGameStyle } from "@/components/game/stage";
import { GameCatalogHost } from "@/components/game/catalog-host";

const AUTH_PAGES = new Set(["/login", "/register"]);

/** 游戏版（K12 学段，profile.scene_style 有值）整屏接管的路由：首页、闯关地图、场景课、知识星图、成就墙、学习报告；不套导航外壳 */
export function isGameRoute(path: string): boolean {
  return (
    path === "/" ||
    path === "/course" ||
    path.startsWith("/course/") ||
    path === "/graph" ||
    path === "/progress" ||
    path === "/report"
  );
}

export function AppShell({ children }: { children: React.ReactNode }) {
  const pathname = usePathname() || "/";
  const loadCatalog = useCatalog((s) => s.load);
  const refreshAuth = useAuth((s) => s.refresh);
  const user = useAuth((s) => s.user);
  const authLoaded = useAuth((s) => s.loaded);
  const adopt = useLearning((s) => s.adopt);

  const bare = AUTH_PAGES.has(pathname);
  const gameStyle = useGameStyle();
  // 学段的 profile 还没到（或出错）时先不画外壳，免得 K12 闪一下方格纸导航
  const profileSettled = useLearning((s) => (s.ready && !!s.profile) || !!s.error);
  const gameRoute = !bare && isGameRoute(pathname);

  useEffect(() => {
    // 学段与教材总表匿名可读（登录 / 注册页的学段列表也用它）；登录 / 注册页不拉登录态
    void loadCatalog();
    if (bare) return;
    void refreshAuth();
    // 只在首次挂载时按入口页决定；从登录页登录后是整页跳转，会重新挂载
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [loadCatalog, refreshAuth]);

  // 登录态确定（或账号的学段 / 教材变了）→ 定下学习上下文
  useEffect(() => {
    if (bare || !authLoaded) return;
    void adopt(user);
  }, [bare, authLoaded, user, adopt]);

  if (bare) {
    return (
      <div key={pathname} className="fade-page flex min-h-dvh flex-col bg-bg text-ink">
        {children}
      </div>
    );
  }

  if (gameRoute && !profileSettled) {
    return <div className="fixed inset-0 bg-[#1d2433]" aria-busy="true" />;
  }
  if (gameRoute && gameStyle) {
    return (
      <>
        {children}
        <GameCatalogHost gameStyle={gameStyle} />
      </>
    );
  }

  return (
    <div className="paper-grid flex min-h-dvh flex-col text-ink md:flex-row print:bg-white print:bg-none">
      <TopBar />
      <div key={pathname} className="fade-page flex min-w-0 flex-1 flex-col pb-16 md:pb-0 print:pb-0 print:animate-none">
        {children}
      </div>
      <BottomNav />
    </div>
  );
}
