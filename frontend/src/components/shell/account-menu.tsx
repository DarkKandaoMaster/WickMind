"use client";

// 账号（手机在顶栏右侧，桌面在侧边栏底部、菜单向上开）：头像圆 + 名字（display_name 优先）；点开向下的小菜单：当前学段 · 教材 / 切换学段与教材 / 学习报告 / 退出登录（退出后整页跳 /login）。

import { useEffect, useRef, useState } from "react";
import Link from "next/link";
import type { AuthUser } from "@/lib/api";
import { Avatar } from "@/components/ui-kit";
import { useAuth } from "@/store/auth";
import { shortVolume, stageOf, textbookOf, useCatalog } from "@/store/catalog";
import { useLearning } from "@/store/learning";
import { cn } from "@/lib/utils";

/** 当前学段 · 教材的显示名（catalog 没加载或认不出 = 空串） */
function useStageLabel(): string {
  const catalog = useCatalog((s) => s.catalog);
  const stageId = useLearning((s) => s.stageId);
  const textbookId = useLearning((s) => s.textbookId);
  const st = stageOf(stageId, catalog);
  if (!st) return "";
  const tb = textbookOf(textbookId, catalog);
  return tb ? `${st.name} · ${tb.short} ${shortVolume(tb.volume)}` : `${st.name} · ${st.grades}`;
}

export const displayName = (user: AuthUser | null) => (user ? user.display_name || user.username : "");

export function AccountMenu({ compact = false }: { compact?: boolean }) {
  const user = useAuth((s) => s.user);
  const loaded = useAuth((s) => s.loaded);
  const logout = useAuth((s) => s.logout);
  const openPanel = useCatalog((s) => s.openPanel);
  const label = useStageLabel();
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

  if (!user) {
    return loaded ? (
      <Link href="/login" prefetch={false} className="ml-auto text-[14px] font-medium no-underline md:ml-0 md:mt-auto">
        去登录
      </Link>
    ) : (
      <span className="ml-auto h-7 w-24 rounded-md shimmer md:ml-0 md:mt-auto md:w-9 xl:w-full" aria-label="正在加载账号" />
    );
  }

  const name = displayName(user);
  return (
    <div ref={box} className="relative ml-auto md:ml-0 md:mt-auto">
      <button
        ref={trigger}
        type="button"
        onClick={() => setOpen((v) => !v)}
        aria-haspopup="menu"
        aria-expanded={open}
        aria-label={`我的账号：${name}`}
        className="flex h-11 cursor-pointer items-center gap-2.5 rounded-lg border-0 bg-transparent px-1 text-[14px] text-ink md:hover:bg-chip xl:w-full xl:px-2"
      >
        <Avatar name={name} size={compact ? 32 : 28} />
        {!compact && <span className="max-w-[10em] truncate md:hidden xl:inline">{name}</span>}
      </button>
      {open && (
        <div role="menu" aria-label="账号" className="panel absolute right-0 top-[calc(100%+4px)] z-50 flex w-[200px] flex-col p-1.5 shadow-[0_8px_24px_rgba(22,33,59,0.12)] md:bottom-[calc(100%+4px)] md:left-0 md:right-auto md:top-auto">
          <div className="flex flex-col gap-0.5 px-2.5 py-2">
            <span className="truncate text-[14px] font-medium">{name}</span>
            {label && <span className="text-[12px] text-ink-2">{label}</span>}
          </div>
          <div className="mx-1 my-1 border-t border-line-soft" />
          <button
            type="button"
            role="menuitem"
            onClick={() => {
              setOpen(false);
              openPanel("popover");
            }}
            className="flex h-9 w-full cursor-pointer items-center rounded-md border-0 bg-transparent px-2.5 text-left text-[14px] text-ink hover:bg-chip"
          >
            切换学段 / 教材
          </button>
          <MenuLink href="/report" onClick={() => setOpen(false)}>
            学习报告（一页 A4）
          </MenuLink>
          <button
            type="button"
            role="menuitem"
            onClick={() => {
              setOpen(false);
              void logout().finally(() => window.location.assign("/login"));
            }}
            className="flex h-9 w-full cursor-pointer items-center rounded-md border-0 bg-transparent px-2.5 text-left text-[14px] text-ink hover:bg-chip"
          >
            退出登录
          </button>
        </div>
      )}
    </div>
  );
}

function MenuLink({ href, onClick, children }: { href: string; onClick: () => void; children: React.ReactNode }) {
  return (
    <Link href={href} role="menuitem" onClick={onClick} className={cn("flex h-9 items-center rounded-md px-2.5 text-[14px] no-underline hover:bg-chip")}>
      {children}
    </Link>
  );
}
