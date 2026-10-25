"use client";

// 顶栏 56（方格纸）：品牌小灯 + WickMind ｜ 课程名 · 班级 ｜ 主导航（选中 = 墨色底白字）｜ 右侧头像 + 名字。
// 学生导航：首页 / 课程 / 我的进度；老师导航：课程 / 课堂 / 作业 / 班级（"课堂"是课堂前端的 /teacher/live）。
// 窄屏（< 768）：顶栏只留品牌与头像，主导航挪到底部 64 高的标签栏（PhoneHome 设计稿）。

import Link from "next/link";
import { usePathname } from "next/navigation";
import type { ReactNode } from "react";
import { Mascot } from "@/components/mascot";
import { AccountMenu } from "./account-menu";
import { useAuth } from "@/store/auth";
import { useProfile } from "@/store/profile";
import { useCurrentClass } from "@/store/teacher";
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
const LiveIcon = (
  <svg width="20" height="20" viewBox="0 0 24 24" {...ICON} aria-hidden>
    <rect x="3" y="4" width="18" height="12" rx="2" />
    <path d="M8 20h8" />
    <path d="M12 16v4" />
  </svg>
);
const ListIcon = (
  <svg width="20" height="20" viewBox="0 0 24 24" {...ICON} aria-hidden>
    <path d="M9 6h11" />
    <path d="M9 12h11" />
    <path d="M9 18h11" />
    <path d="M4 6l1 1 2-2" />
    <path d="M4 12l1 1 2-2" />
    <path d="M4 18l1 1 2-2" />
  </svg>
);
const PeopleIcon = (
  <svg width="20" height="20" viewBox="0 0 24 24" {...ICON} aria-hidden>
    <circle cx="9" cy="8" r="3.5" />
    <path d="M2.5 20a6.5 6.5 0 0 1 13 0" />
    <path d="M16 4.5a3.5 3.5 0 0 1 0 7" />
    <path d="M18 14.5a6.5 6.5 0 0 1 3.5 5.5" />
  </svg>
);

const STUDENT_NAV: NavItem[] = [
  { href: "/", label: "首页", match: (p) => p === "/" || p.startsWith("/assignments"), icon: HomeIcon },
  { href: "/course", label: "课程", match: (p) => p.startsWith("/course") || p.startsWith("/chat"), icon: BookIcon },
  { href: "/progress", label: "我的进度", match: (p) => p.startsWith("/progress") || p.startsWith("/report") || p.startsWith("/map"), icon: ChartIcon },
];

const TEACHER_NAV: NavItem[] = [
  { href: "/teacher", label: "课程", match: (p) => p === "/teacher" || p.startsWith("/teacher/topics"), icon: BookIcon },
  { href: "/teacher/live", label: "课堂", match: (p) => p.startsWith("/teacher/live"), icon: LiveIcon },
  { href: "/teacher/assignments", label: "作业", match: (p) => p.startsWith("/teacher/assignments"), icon: ListIcon },
  { href: "/teacher/class", label: "班级", match: (p) => p.startsWith("/teacher/class") || p.startsWith("/report"), icon: PeopleIcon },
];

export function useNav(): NavItem[] {
  const role = useAuth((s) => s.user?.role);
  return role === "teacher" ? TEACHER_NAV : STUDENT_NAV;
}

export function TopBar() {
  const path = usePathname() || "/";
  const nav = useNav();
  const user = useAuth((s) => s.user);
  const course = useProfile((s) => s.pack?.name ?? "");
  const cls = useCurrentClass();
  const className = user?.role === "teacher" ? cls?.name : user?.class?.name;
  const label = [course, className].filter(Boolean).join(" · ");
  const home = user?.role === "teacher" ? "/teacher" : "/";

  return (
    <header className="sticky top-0 z-40 flex h-14 shrink-0 items-center gap-3 border-b border-line bg-panel px-4 print:hidden md:gap-7 md:px-6">
      <Link href={home} className="flex min-h-11 items-center gap-2.5 text-[16px] font-bold text-ink no-underline">
        <Mascot size={22} />
        <span>WickMind</span>
      </Link>
      {label && (
        <>
          <span className="hidden h-[22px] w-px bg-line md:block" aria-hidden />
          <span className="hidden truncate text-[14px] text-ink-2 md:block">{label}</span>
        </>
      )}
      <nav aria-label="主导航" className="ml-6 hidden gap-1 md:flex">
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
