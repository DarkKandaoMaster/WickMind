"use client";

// 学段选择器：圆点 + 名称 + chevron，展开是一张带阴影的小面板（圆点 + 名称 + 适龄 + 勾）。
// 没用 Base UI Select——画板里每项要三段内容，手写一个 listbox 更贴合，也少一层依赖。

import { useEffect, useRef, useState } from "react";
import { Check, ChevronDown } from "lucide-react";
import { useProfile } from "@/store/profile";
import { cn } from "@/lib/utils";

export function ProfileSelect() {
  const pack = useProfile((s) => s.pack);
  const profileId = useProfile((s) => s.profileId);
  const setProfile = useProfile((s) => s.setProfile);
  const [open, setOpen] = useState(false);
  /** 键盘高亮项下标（roving tabindex：只有它 tabIndex=0 并拿焦点） */
  const [active, setActive] = useState(0);
  const boxRef = useRef<HTMLDivElement>(null);
  const triggerRef = useRef<HTMLButtonElement>(null);
  const optionRefs = useRef<(HTMLButtonElement | null)[]>([]);

  useEffect(() => {
    if (!open) return;
    const onDown = (e: PointerEvent) => {
      if (!boxRef.current?.contains(e.target as Node)) setOpen(false);
    };
    document.addEventListener("pointerdown", onDown);
    return () => document.removeEventListener("pointerdown", onDown);
  }, [open]);

  // 展开时把焦点放到高亮项上（方向键就直接能用；关闭时焦点还给触发按钮）
  useEffect(() => {
    if (open) optionRefs.current[active]?.focus();
  }, [open, active]);

  const current = pack?.profiles.find((p) => p.id === profileId) ?? null;
  if (!pack) return <div className="h-10 w-full rounded-lg shimmer" />;

  const profiles = pack.profiles;
  const close = (focusTrigger = true) => {
    setOpen(false);
    if (focusTrigger) triggerRef.current?.focus();
  };
  const openAt = (idx: number) => {
    setActive(Math.max(0, idx));
    setOpen(true);
  };
  const choose = (id: string) => {
    setProfile(id);
    close();
  };
  /** 列表里的方向键 / Home / End / Enter / 空格 / Esc */
  const onListKey = (e: React.KeyboardEvent) => {
    const last = profiles.length - 1;
    if (e.key === "ArrowDown") {
      e.preventDefault();
      setActive((i) => (i >= last ? 0 : i + 1));
    } else if (e.key === "ArrowUp") {
      e.preventDefault();
      setActive((i) => (i <= 0 ? last : i - 1));
    } else if (e.key === "Home") {
      e.preventDefault();
      setActive(0);
    } else if (e.key === "End") {
      e.preventDefault();
      setActive(last);
    } else if (e.key === "Enter" || e.key === " ") {
      // 自己处理并阻止默认，免得再触发一次按钮原生的 click
      e.preventDefault();
      const p = profiles[active];
      if (p) choose(p.id);
    } else if (e.key === "Escape" || e.key === "Tab") {
      e.preventDefault();
      close();
    }
  };

  return (
    <div ref={boxRef} className="relative">
      <button
        ref={triggerRef}
        type="button"
        onClick={() => (open ? close(false) : openAt(profiles.findIndex((p) => p.id === profileId)))}
        onKeyDown={(e) => {
          if (e.key === "ArrowDown" || e.key === "ArrowUp") {
            e.preventDefault();
            openAt(e.key === "ArrowDown" ? 0 : profiles.length - 1);
          }
        }}
        aria-haspopup="listbox"
        aria-expanded={open}
        className="flex h-10 w-full items-center gap-[9px] rounded-lg border bg-card px-3 text-left transition-colors hover:bg-muted/60"
      >
        <i className="size-2 shrink-0 rounded-full bg-primary" aria-hidden />
        <span className="min-w-0 flex-1 truncate text-[14px]">{current?.name ?? "选择学段"}</span>
        <ChevronDown className={cn("size-4 shrink-0 text-muted-foreground transition-transform", open && "rotate-180")} aria-hidden />
      </button>

      {open && (
        <div
          role="listbox"
          aria-label="选择学段"
          onKeyDown={onListKey}
          className="absolute left-0 right-0 top-full z-40 mt-1.5 rounded-lg border bg-card p-1.5 shadow-[0_8px_32px_rgba(0,0,0,0.12)]"
        >
          {profiles.map((p, i) => {
            const on = p.id === profileId;
            return (
              <button
                key={p.id}
                ref={(el) => {
                  optionRefs.current[i] = el;
                }}
                role="option"
                aria-selected={on}
                tabIndex={i === active ? 0 : -1}
                data-theme={p.theme}
                onMouseEnter={() => setActive(i)}
                onClick={() => choose(p.id)}
                className={cn(
                  "flex h-10 w-full items-center gap-[9px] rounded-lg px-2 text-left outline-none transition-colors",
                  on ? "bg-muted" : "hover:bg-muted/60",
                  i === active && "ring-2 ring-primary/50",
                )}
              >
                <i className="size-2 shrink-0 rounded-full bg-primary" aria-hidden />
                <span className={cn("shrink-0 text-[14px]", on && "font-semibold")}>{p.name}</span>
                <span className="min-w-0 flex-1 truncate text-[12px] text-muted-foreground">{p.audience}</span>
                {on && <Check className="size-[15px] shrink-0 text-primary" aria-hidden />}
              </button>
            );
          })}
        </div>
      )}
    </div>
  );
}
