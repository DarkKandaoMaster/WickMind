"use client";

// 顶栏 56（方格纸）：品牌小灯 + WickMind ｜ "学段 · 教材"胶囊（点开选择面板，components/catalog/）｜ 主导航（选中 = 墨色底白字）｜ 右侧头像 + 名字。
// 导航：首页 / 目录 / 知识图谱 / 我的进度。
// 窄屏（< 768）：顶栏留品牌（只剩小灯）、胶囊（只显示学段名）与头像，主导航挪到底部 64 高的标签栏（PhoneHome 设计稿）。

import Link from "next/link";
import { usePathname } from "next/navigation";
import type { ReactNode } from "react";
import { Mascot } from "@/components/mascot";
import { StageChip } from "@/components/catalog/stage-chip";
import { AccountMenu } from "./account-menu";
import { cn } from "@/lib/utils";

interface NavItem {
  href: string;
  label: string;
  /** 这个前缀下的页面都算选中 */
  match: (path: string) => boolean;
  icon: ReactNode;
}

const ICON = { fill: "none", stroke: "currentColor", strokeWidth: 2, strokeLinejoin: "round" as const, strokeLinecap: "round" as const };

const HomeIcon = (
  <svg width="20" height="20" viewBox="0 0 24 24" {...ICON} aria-hidden>
    <path d="M3.5 10.5L12 3.5l8.5 7" />
    <path d="M5.5 9v11h13V9" />
    <path d="M10 20v-6h4v6" />
  </svg>
);
const BookIcon = (
  <svg width="20" height="20" viewBox="0 0 24 24" {...ICON} aria-hidden>
    <path d="M4 19.5A2.5 2.5 0 0 1 6.5 17H20" />
    <path d="M6.5 2H20v20H6.5A2.5 2.5 0 0 1 4 19.5v-15A2.5 2.5 0 0 1 6.5 2z" />
  </svg>
);
const ChartIcon = (
  <svg width="20" height="20" viewBox="0 0 24 24" {...ICON} aria-hidden>
    <path d="M4 20V10" />
    <path d="M10 20V4" />
    <path d="M16 20v-7" />
    <path d="M22 20H2" />
  </svg>
);
const GraphIcon = (
  <svg width="20" height="20" viewBox="0 0 24 24" {...ICON} aria-hidden>
    <circle cx="6" cy="6" r="2.5" />
    <circle cx="18" cy="8" r="2.5" />
    <circle cx="9" cy="18" r="2.5" />
    <path d="M8.3 7.1l7.4 0.8" />
    <path d="M6.8 8.4l1.5 7.2" />
    <path d="M16.3 9.9l-5.6 6.3" />
  </svg>
);

const NAV: NavItem[] = [
  { href: "/", label: "首页", match: (p) => p === "/", icon: HomeIcon },
  { href: "/course", label: "目录", match: (p) => p.startsWith("/course") || p.startsWith("/chat"), icon: BookIcon },
  { href: "/graph", label: "知识图谱", match: (p) => p.startsWith("/graph"), icon: GraphIcon },
  { href: "/progress", label: "我的进度", match: (p) => p.startsWith("/progress") || p.startsWith("/report") || p.startsWith("/map"), icon: ChartIcon },
];

export function useNav(): NavItem[] {
  return NAV;
}

export function TopBar() {
  const path = usePathname() || "/";
  const nav = useNav();

  return (
    <header className="sticky top-0 z-40 flex h-14 shrink-0 items-center gap-3 border-b border-line bg-panel px-4 print:hidden md:gap-7 md:px-6">
      <Link href="/" className="flex min-h-11 items-center gap-2.5 text-[16px] font-bold text-ink no-underline">
        <Mascot size={22} />
        <span className="hidden sm:inline">WickMind</span>
      </Link>
      <span className="hidden h-[22px] w-px bg-line md:block" aria-hidden />
      <StageChip />
      <nav aria-label="主导航" className="ml-2 hidden shrink-0 gap-1 md:flex">
        {nav.map((item) => {
          const on = item.match(path);
          return (
            <Link
              key={item.href}
              href={item.href}
              aria-current={on ? "page" : undefined}
              className={cn(
                "rounded-md px-3.5 py-1.5 text-[14px] no-underline transition-colors",
                on ? "bg-ink font-medium text-white hover:text-white" : "text-ink hover:bg-chip",
              )}
            >
              {item.label}
            </Link>
          );
        })}
      </nav>
      <AccountMenu />
    </header>
  );
}

/** 窄屏底部标签栏（md 以上不显示） */
export function BottomNav() {
  const path = usePathname() || "/";
  const nav = useNav();
  return (
    <nav
      aria-label="主导航"
      className="fixed inset-x-0 bottom-0 z-40 flex h-16 items-center gap-1 border-t border-line bg-panel px-1 print:hidden md:hidden"
    >
      {nav.map((item) => {
        const on = item.match(path);
        return (
          <Link
            key={item.href}
            href={item.href}
            aria-current={on ? "page" : undefined}
            className={cn(
              "flex min-h-[52px] flex-1 flex-col items-center justify-center gap-[3px] text-[12px] no-underline",
              on ? "font-bold text-ink" : "text-ink-2",
            )}
          >
            {item.icon}
            <span>{item.label}</span>
          </Link>
        );
      })}
    </nav>
  );
}
