"use client";

// 侧边栏（272）：品牌（小灯 + 衬线 WickMind + 收起）→ 新对话（Ctrl K）→ 学习地图（已掌握 / 总节数）→（老师）教学
// → 分割线 → 会话列表 → 底部账号区（头像 + 姓名 / 本地使用 + 角色，点开菜单：学习报告 / 登录 / 退出）。

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { GraduationCap, Map as MapIcon, PanelLeftClose, Plus } from "lucide-react";
import { Mascot } from "@/components/mascot";
import { useAuth } from "@/store/auth";
import { useOverview } from "@/store/overview";
import { HOME_INPUT_ID, useShell } from "@/store/shell";
import { cn } from "@/lib/utils";
import { AccountMenu } from "./account-menu";
import { SessionList } from "./session-list";

export function Sidebar() {
  const router = useRouter();
  const pathname = usePathname();
  const toggle = useShell((s) => s.toggle);
  const overview = useOverview((s) => s.data);
  const onMap = pathname === "/map";
  const teacher = useAuth((s) => s.user?.role === "teacher");
  const onTeach = pathname.startsWith("/teacher");

  return (
    <aside className="relative flex h-dvh w-[272px] shrink-0 flex-col overflow-hidden border-r bg-sidebar">
      {/* 品牌：小灯（课程包唯一主题的底座）+ 衬线 WickMind */}
      <div className="flex h-16 shrink-0 items-center gap-2.5 pl-[18px] pr-3">
        <Mascot size={28} />
        <span className="font-serif text-[19px] font-bold">WickMind</span>
        <span className="flex-1" />
        <button
          type="button"
          onClick={toggle}
          aria-label="收起侧边栏"
          title="收起侧边栏"
          className="flex size-[34px] items-center justify-center rounded-[9px] text-muted-foreground transition-colors hover:bg-sidebar-accent hover:text-foreground"
        >
          <PanelLeftClose className="size-[18px]" aria-hidden />
        </button>
      </div>

      <div className="flex shrink-0 flex-col gap-1 px-3.5 pb-1.5">
        <button
          type="button"
          onClick={() => {
            if (pathname === "/") document.getElementById(HOME_INPUT_ID)?.focus();
            else router.push("/");
          }}
          className="flex h-11 w-full items-center gap-2.5 rounded-xl border bg-card px-3.5 text-left text-[15px] font-medium transition-colors hover:bg-background"
        >
          <Plus className="size-[18px]" aria-hidden />
          <span className="flex-1">新对话</span>
          <kbd className="rounded-md border px-1.5 py-px font-mono text-[11.5px] font-normal text-muted-foreground">Ctrl K</kbd>
        </button>
        <Link
          href="/map"
          aria-current={onMap ? "page" : undefined}
          className={cn(
            "flex h-[42px] items-center gap-2.5 rounded-xl px-3.5 text-[15px] font-medium transition-colors hover:bg-sidebar-accent",
            onMap && "bg-sidebar-accent",
          )}
        >
          <MapIcon className="size-[18px]" aria-hidden />
          <span className="flex-1">学习地图</span>
          {overview && (
            <span className="font-mono text-[12px] text-muted-foreground" title={`已掌握 ${overview.mastered} 节，共 ${overview.total} 节`}>
              {overview.mastered} / {overview.total}
            </span>
          )}
        </Link>
        {teacher && (
          <Link
            href="/teacher"
            aria-current={onTeach ? "page" : undefined}
            className={cn(
              "flex h-[42px] items-center gap-2.5 rounded-xl px-3.5 text-[15px] font-medium transition-colors hover:bg-sidebar-accent",
              onTeach && "bg-sidebar-accent",
            )}
          >
            <GraduationCap className="size-[18px]" aria-hidden />
            <span className="flex-1">教学</span>
          </Link>
        )}
      </div>

      <div className="mx-3.5 mt-1.5 border-t" />
      <SessionList />

      <AccountMenu />
    </aside>
  );
}
