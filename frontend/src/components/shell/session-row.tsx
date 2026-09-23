"use client";

// 一行会话：上课会话前是节号标签、自由提问前是学段主色圆点；hover 时右侧出现"重命名 / 删除"；
// 重命名是行内 input（Enter 确认 / Esc 取消 / 失焦确认），删除是行内确认，都不弹窗。

import { useEffect, useRef, useState } from "react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { Pencil, Trash2 } from "lucide-react";
import type { SessionSummary } from "@/lib/api";
import { useChat } from "@/store/chat";
import { useProfile } from "@/store/profile";
import { useSessions } from "@/store/sessions";
import { cn } from "@/lib/utils";

type Mode = "idle" | "rename" | "confirm-delete";

export function SessionRow({ session, active }: { session: SessionSummary; active: boolean }) {
  const router = useRouter();
  const pathname = usePathname();
  const pack = useProfile((s) => s.pack);
  const rename = useSessions((s) => s.rename);
  const remove = useSessions((s) => s.remove);
  const [mode, setMode] = useState<Mode>("idle");
  const [draft, setDraft] = useState(session.title);
  const input = useRef<HTMLInputElement>(null);
  const link = useRef<HTMLAnchorElement>(null);
  const committed = useRef(false);
  /** 从 rename / confirm-delete 回到 idle 时把焦点还给这一行的链接（键盘用户别掉焦点） */
  const refocus = useRef(false);

  const profile = pack?.profiles.find((p) => p.id === session.profile_id) ?? null;

  useEffect(() => {
    if (mode === "idle" && refocus.current) {
      refocus.current = false;
      link.current?.focus();
      return;
    }
    if (mode === "rename") {
      setDraft(session.title);
      committed.current = false;
      // 下一帧再聚焦，否则刚挂载的 input 拿不到光标
      requestAnimationFrame(() => {
        input.current?.focus();
        input.current?.select();
      });
    }
  }, [mode, session.title]);

  const commit = () => {
    if (committed.current) return;
    committed.current = true;
    const t = draft.trim();
    refocus.current = true;
    setMode("idle");
    if (t && t !== session.title) void rename(session.id, t).catch(() => undefined);
  };

  if (mode === "rename") {
    return (
      <input
        ref={input}
        value={draft}
        aria-label="会话标题"
        onChange={(e) => setDraft(e.target.value)}
        onBlur={commit}
        onKeyDown={(e) => {
          if (e.key === "Enter") {
            e.preventDefault();
            commit();
          } else if (e.key === "Escape") {
            e.preventDefault();
            committed.current = true;
            refocus.current = true;
            setMode("idle");
          }
        }}
        className="h-9 w-full rounded-[9px] border bg-card px-2.5 text-[14px] outline-none focus:border-primary"
      />
    );
  }

  if (mode === "confirm-delete") {
    return (
      <div className="flex h-9 items-center gap-1.5 rounded-[9px] bg-sidebar-accent px-2">
        <span className="min-w-0 flex-1 truncate text-[13px]">删除这个会话？</span>
        <button
          type="button"
          onClick={() => {
            void remove(session.id).catch(() => undefined);
            // 删的是当前会话：先掐掉还在跑的流，再回首页
            if (pathname === `/chat/${session.id}`) {
              useChat.getState().stop();
              router.push("/");
            }
          }}
          className="h-7 shrink-0 rounded-md px-2 text-[12px] font-semibold text-danger transition-colors hover:bg-danger/10"
        >
          删除
        </button>
        <button
          type="button"
          onClick={() => {
            refocus.current = true;
            setMode("idle");
          }}
          className="h-7 shrink-0 rounded-md px-2 text-[12px] text-foreground-2 transition-colors hover:bg-card"
        >
          取消
        </button>
      </div>
    );
  }

  // 上课会话：节号小标签（该会话学段的 deep 字 + soft 底）+ 知识点名；自由提问：学段主色 7px 圆点 + 标题
  const title = session.topic?.title || session.title || "未命名会话";
  return (
    <div
      data-theme={profile?.theme}
      className={cn(
        "group flex h-9 items-center gap-2 rounded-[9px] pl-1.5 pr-1.5 transition-colors hover:bg-sidebar-accent",
        active && "bg-sidebar-accent",
      )}
    >
      <span className="flex w-[34px] shrink-0 justify-center" aria-hidden>
        {session.topic ? (
          <span className="rounded-md bg-primary-soft px-[5px] font-mono text-[11.5px] font-medium leading-[18px] text-primary-deep">
            {session.topic.number}
          </span>
        ) : (
          <i className="size-[7px] rounded-full bg-primary" />
        )}
      </span>
      <Link
        ref={link}
        href={`/chat/${session.id}`}
        title={title}
        className={cn(
          "min-w-0 flex-1 truncate py-2 text-[14px] leading-tight text-foreground-2",
          active && "font-semibold text-foreground",
          !session.title && !session.topic && "italic text-muted-foreground",
        )}
      >
        {title}
      </Link>

      {/* hover / 聚焦时出现两个操作按钮 */}
      <span className="hidden shrink-0 items-center gap-0.5 group-hover:flex group-focus-within:flex">
        <button
          type="button"
          onClick={() => setMode("rename")}
          aria-label="重命名"
          title="重命名"
          className="flex size-7 items-center justify-center rounded-md text-foreground-2 transition-colors hover:bg-card hover:text-foreground"
        >
          <Pencil className="size-[15px]" aria-hidden />
        </button>
        <button
          type="button"
          onClick={() => setMode("confirm-delete")}
          aria-label="删除"
          title="删除"
          className="flex size-7 items-center justify-center rounded-md text-foreground-2 transition-colors hover:bg-card hover:text-danger"
        >
          <Trash2 className="size-[15px]" aria-hidden />
        </button>
      </span>
    </div>
  );
}
