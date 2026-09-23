"use client";

// 侧边栏底部账号区：头像 + 用户名（未登录 = "本地使用 / 未登录"）+ 学段胶囊。
// 点击整块展开向上弹出的菜单：切换学段（学段是用户属性）/ 导出学习报告 / 登录、注册 / 退出登录。
// 课程包只有一个学段时（将来的数据结构版）不显示胶囊和学段列表。

import { useEffect, useRef, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { Check, ChevronDown, FileText, LogIn, LogOut, User, UserPlus } from "lucide-react";
import { useAuth } from "@/store/auth";
import { useCurrentProfile, useProfile } from "@/store/profile";
import { cn } from "@/lib/utils";

export function AccountMenu() {
  const router = useRouter();
  const pack = useProfile((s) => s.pack);
  const profileId = useProfile((s) => s.profileId);
  const setProfile = useProfile((s) => s.setProfile);
  const current = useCurrentProfile();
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

  const profiles = pack?.profiles ?? [];
  const multi = profiles.length > 1;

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
              <span className="truncate text-[14px] font-medium">{user.username}</span>
              <span className="text-[12px] text-muted-foreground">已登录</span>
            </>
          ) : (
            <>
              <span className="text-[14px]">本地使用</span>
              <span className="text-[12px] text-muted-foreground">未登录</span>
            </>
          )}
        </span>
        {multi && current && (
          <span
            data-theme={current.theme}
            className="flex h-[30px] shrink-0 items-center gap-1.5 rounded-full bg-primary-soft pl-2.5 pr-2 text-[12.5px] font-semibold text-primary-deep"
          >
            <i className="size-[7px] rounded-full bg-primary" aria-hidden />
            {current.name}
            <ChevronDown className={cn("size-3.5 transition-transform", open && "rotate-180")} aria-hidden />
          </span>
        )}
      </button>

      {open && (
        <div
          role="menu"
          aria-label="账号与学段"
          className="absolute bottom-[calc(100%+6px)] left-3 right-3 z-40 rounded-[14px] border bg-card p-1.5 shadow-pop"
        >
          {multi && (
            <>
              <div className="px-2.5 pb-1 pt-1.5 text-[12px] font-semibold tracking-[0.04em] text-muted-foreground">学段</div>
              {profiles.map((p) => {
                const on = p.id === profileId;
                return (
                  <button
                    key={p.id}
                    type="button"
                    role="menuitemradio"
                    aria-checked={on}
                    data-theme={p.theme}
                    onClick={() => {
                      setProfile(p.id);
                      setOpen(false);
                    }}
                    className={cn(
                      "flex h-10 w-full items-center gap-2.5 rounded-[10px] px-2.5 text-left transition-colors hover:bg-muted",
                      on && "bg-muted",
                    )}
                  >
                    <i className="size-2 shrink-0 rounded-full bg-primary" aria-hidden />
                    <span className={cn("shrink-0 text-[14px]", on && "font-semibold")}>{p.name}</span>
                    <span className="min-w-0 flex-1 truncate text-[12px] text-muted-foreground">{p.audience}</span>
                    {on && <Check className="size-[15px] shrink-0 text-primary" aria-hidden />}
                  </button>
                );
              })}
              <div className="mx-1.5 my-1.5 border-t" />
            </>
          )}
          <Link
            href={`/report?profile=${encodeURIComponent(profileId ?? "")}`}
            role="menuitem"
            onClick={() => setOpen(false)}
            className="flex h-10 items-center gap-2.5 rounded-[10px] px-2.5 text-[14px] transition-colors hover:bg-muted"
          >
            <FileText className="size-4 text-foreground-2" aria-hidden />
            导出学习报告
            <span className="ml-auto text-[12px] text-muted-foreground">给家长 / 老师</span>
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
