"use client";

// 侧边栏底部账号区：头像 + 姓名（display_name 优先，否则用户名）+ 角色（老师 / 学生）；未登录 = "本地使用 / 未登录"。
// 点击整块展开向上弹出的菜单：导出学习报告 / 登录、注册 / 退出登录。

import { useEffect, useRef, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { ChevronUp, FileText, LogIn, LogOut, User, UserPlus } from "lucide-react";
import type { AuthUser } from "@/lib/api";
import { useAuth } from "@/store/auth";
import { cn } from "@/lib/utils";

/** 角色显示名：teacher → 老师，其它（含后端还没给 role）→ 学生 */
export function roleLabel(user: AuthUser): string {
  return user.role === "teacher" ? "老师" : "学生";
}

export function AccountMenu() {
  const router = useRouter();
  const user = useAuth((s) => s.user);
  const logout = useAuth((s) => s.logout);
  const [open, setOpen] = useState(false);
  const box = useRef<HTMLDivElement>(null);
  const trigger = useRef<HTMLButtonElement>(null);

  useEffect(() => {
    if (!open) return;
    const onDown = (e: PointerEvent) => {
      if (!box.current?.contains(e.target as Node)) setOpen(false);
    };
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        setOpen(false);
        trigger.current?.focus();
      }
    };
    document.addEventListener("pointerdown", onDown);
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("pointerdown", onDown);
      document.removeEventListener("keydown", onKey);
    };
  }, [open]);

  return (
    <div ref={box} className="relative shrink-0 border-t">
      <button
        ref={trigger}
        type="button"
        onClick={() => setOpen((v) => !v)}
        aria-haspopup="menu"
        aria-expanded={open}
        className="flex h-16 w-full items-center gap-2.5 pl-[18px] pr-3.5 text-left transition-colors hover:bg-sidebar-accent/60"
      >
        <span className="flex size-8 shrink-0 items-center justify-center rounded-full bg-desk text-foreground-2">
          <User className="size-[17px]" aria-hidden />
        </span>
        <span className="flex min-w-0 flex-1 flex-col">
          {user ? (
            <>
              <span className="truncate text-[14px] font-medium">{user.display_name || user.username}</span>
              <span className="text-[12px] text-muted-foreground">{roleLabel(user)}</span>
            </>
          ) : (
            <>
              <span className="text-[14px]">本地使用</span>
              <span className="text-[12px] text-muted-foreground">未登录</span>
            </>
          )}
        </span>
        <ChevronUp className={cn("size-4 shrink-0 text-muted-foreground transition-transform", !open && "rotate-180")} aria-hidden />
      </button>

      {open && (
        <div
          role="menu"
          aria-label="账号"
          className="absolute bottom-[calc(100%+6px)] left-3 right-3 z-40 rounded-[14px] border bg-card p-1.5 shadow-pop"
        >
          <Link
            href="/report"
            role="menuitem"
            onClick={() => setOpen(false)}
            className="flex h-10 items-center gap-2.5 rounded-[10px] px-2.5 text-[14px] transition-colors hover:bg-muted"
          >
            <FileText className="size-4 text-foreground-2" aria-hidden />
            导出学习报告
            <span className="ml-auto text-[12px] text-muted-foreground">一页 A4</span>
          </Link>
          <div className="mx-1.5 my-1.5 border-t" />
          {user ? (
            <button
              type="button"
              role="menuitem"
              onClick={() => {
                setOpen(false);
                void logout().then(() => router.push("/"));
              }}
              className="flex h-10 w-full items-center gap-2.5 rounded-[10px] px-2.5 text-left text-[14px] transition-colors hover:bg-muted"
            >
              <LogOut className="size-4 text-foreground-2" aria-hidden />
              退出登录
            </button>
          ) : (
            <>
              <Link
                href="/login"
                role="menuitem"
                onClick={() => setOpen(false)}
                className="flex h-10 items-center gap-2.5 rounded-[10px] px-2.5 text-[14px] transition-colors hover:bg-muted"
              >
                <LogIn className="size-4 text-foreground-2" aria-hidden />
                登录
              </Link>
              <Link
                href="/register"
                role="menuitem"
                onClick={() => setOpen(false)}
                className="flex h-10 items-center gap-2.5 rounded-[10px] px-2.5 text-[14px] transition-colors hover:bg-muted"
              >
                <UserPlus className="size-4 text-foreground-2" aria-hidden />
                注册
                <span className="ml-auto text-[12px] text-muted-foreground">本机记录会并入新账号</span>
              </Link>
            </>
          )}
        </div>
      )}
    </div>
  );
}
