"use client";

// 导航外壳（11-18 起桌面是左侧边栏）：同一个 <header> 按宽度换形态，里面的学段胶囊 / 账号菜单只挂一份。
// ≥ 1280：侧边栏 224 宽——品牌、"学段 · 教材"卡（点开选择面板，components/catalog/）、主导航（图标 + 文字，选中 = 品牌蓝浅底深字）、底部头像 + 名字。
// 768～1279：收成 64 宽的图标栏（节页 / 提问页是两栏，留宽度给内容）。
// < 768：顶栏 56（小灯、学段胶囊、头像），主导航挪到底部 64 高的标签栏。
// 导航：首页 / 目录 / 知识图谱 / 我的进度。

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
    <header
      className={cn(
        "sticky top-0 z-40 flex h-14 shrink-0 items-center gap-3 border-b border-line bg-panel px-4 print:hidden",
        "md:h-dvh md:w-16 md:flex-col md:gap-4 md:self-start md:border-b-0 md:border-r md:px-3 md:py-4 xl:w-56 xl:items-stretch",
      )}
    >
      <Link href="/" className="flex min-h-11 items-center gap-2.5 text-[16px] font-bold text-ink no-underline xl:px-2 xl:text-[17px]">
        <Mascot size={26} />
        <span className="hidden sm:inline md:hidden xl:inline">WickMind</span>
      </Link>
      <StageChip />
      <nav aria-label="主导航" className="hidden shrink-0 flex-col gap-1 md:flex">
        {nav.map((item) => {
          const on = item.match(path);
          return (
            <Link
              key={item.href}
              href={item.href}
              aria-current={on ? "page" : undefined}
              title={item.label}
              className={cn(
                "flex size-10 items-center justify-center gap-3 rounded-lg text-[14px] no-underline transition-colors xl:w-full xl:justify-start xl:px-3",
                on ? "bg-brand-soft font-bold text-brand-deep hover:text-brand-deep" : "text-ink-2 hover:bg-chip hover:text-ink",
              )}
            >
              {item.icon}
              <span className="hidden xl:inline">{item.label}</span>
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
              on ? "font-bold text-brand-deep" : "text-ink-2",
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
