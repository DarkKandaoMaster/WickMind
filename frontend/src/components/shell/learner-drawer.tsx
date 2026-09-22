"use client";

// 学习记录抽屉：从侧边栏底部弹出的 380×640 面板（fixed 定位，点外部 / Esc 关闭）。
// 掌握度按 (pack, profile, topic) 隔离，所以面板里先选学段——切换只影响面板内的数据，
// 不改全局当前学段。

import { useEffect, useRef, useState } from "react";
import { ChevronRight, RotateCcw, Sparkles, X } from "lucide-react";
import { api, type Mastery } from "@/lib/api";
import { useProfile } from "@/store/profile";
import { useSessions } from "@/store/sessions";
import { cn } from "@/lib/utils";

interface Props {
  mastery: Mastery[];
  onClose: () => void;
  onReload: () => Promise<void> | void;
  /** 点"小灯的建议"：以该学段新建会话，把建议文案当首条消息发出去 */
  onStart: (text: string, profileId: string) => void;
}

const WEEK = 7 * 86_400_000;

export function LearnerDrawer({ mastery, onClose, onReload, onStart }: Props) {
  const pack = useProfile((s) => s.pack);
  const currentId = useProfile((s) => s.profileId);
  const sessions = useSessions((s) => s.items);
  const [viewId, setViewId] = useState<string | null>(currentId);
  const [confirmReset, setConfirmReset] = useState(false);
  const box = useRef<HTMLDivElement>(null);
  const closeBtn = useRef<HTMLButtonElement>(null);

  // 打开时把焦点移进面板，关闭时还给触发它的那颗按钮（键盘 / 读屏用户）
  useEffect(() => {
    const opener = document.activeElement as HTMLElement | null;
    const panel = box.current;
    closeBtn.current?.focus();
    return () => {
      const back =
        opener && document.contains(opener) && !panel?.contains(opener)
          ? opener
          : document.querySelector<HTMLElement>("[data-learner-toggle]");
      back?.focus();
    };
  }, []);

  useEffect(() => {
    const onDown = (e: PointerEvent) => {
      const t = e.target as Node;
      // 侧边栏底部那颗"学习记录"按钮由它自己 toggle，这里只管面板外的其它地方
      if (!box.current?.contains(t) && !(t instanceof Element && t.closest("[data-learner-toggle]"))) onClose();
    };
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    document.addEventListener("pointerdown", onDown);
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("pointerdown", onDown);
      document.removeEventListener("keydown", onKey);
    };
  }, [onClose]);

  const profiles = pack?.profiles ?? [];
  const view = profiles.find((p) => p.id === viewId) ?? profiles.find((p) => p.id === currentId) ?? profiles[0] ?? null;
  const rows = view ? mastery.filter((m) => m.profile_id === view.id) : [];
  const recent = view
    ? sessions.filter((s) => s.profile_id === view.id && Date.now() - new Date(s.updated_at).getTime() < WEEK).length
    : 0;

  // 掌握度最低的两个知识点 → 两条建议
  const weak = [...rows].sort((a, b) => a.score - b.score).slice(0, 2);
  const tips = weak.map((m, i) => {
    const name = m.title || m.topic_id;
    return i === 0 ? `复习一下「${name}」，做个小练习` : `「${name}」还没怎么学，带我入门一下`;
  });

  const reset = async () => {
    if (!view) return;
    if (!confirmReset) {
      setConfirmReset(true);
      return;
    }
    setConfirmReset(false);
    try {
      await api.resetMastery(view.id);
      await onReload();
    } catch {
      /* 重置失败：面板保持原样 */
    }
  };

  return (
    <div
      ref={box}
      role="dialog"
      aria-modal="true"
      aria-label="学习记录"
      data-theme={view?.theme}
      className="fixed bottom-24 left-4 z-50 flex h-[640px] max-h-[calc(100dvh-140px)] w-[380px] flex-col overflow-hidden rounded-2xl border bg-card p-4 shadow-[0_8px_32px_rgba(0,0,0,0.12)]"
    >
      <div className="flex shrink-0 items-center gap-2">
        <span className="flex-1 text-[16px] font-semibold">学习记录</span>
        <button
          ref={closeBtn}
          type="button"
          onClick={onClose}
          aria-label="关闭"
          className="flex size-7 items-center justify-center rounded-md text-foreground-2 transition-colors hover:bg-muted hover:text-foreground"
        >
          <X className="size-4" aria-hidden />
        </button>
      </div>

      {profiles.length > 1 && (
        <div className="mt-3 flex shrink-0 flex-wrap items-center gap-1.5">
          {profiles.map((p) => {
            const on = p.id === view?.id;
            return (
              <button
                key={p.id}
                type="button"
                data-theme={p.theme}
                aria-pressed={on}
                onClick={() => {
                  setViewId(p.id);
                  setConfirmReset(false);
                }}
                className={cn(
                  "h-7 rounded-full px-[11px] text-[12px] transition-colors",
                  on ? "bg-primary font-semibold text-primary-foreground" : "border bg-card text-foreground-2 hover:bg-muted",
                )}
              >
                {p.name}
              </button>
            );
          })}
        </div>
      )}

      <div className="mt-3 shrink-0 text-[13px] text-muted-foreground">
        已学 {rows.length} 个知识点
        {recent > 0 && ` · 最近 7 天 ${recent} 次对话`}
      </div>

      <div className="mt-3 flex min-h-0 flex-1 flex-col gap-[13px] overflow-y-auto pr-0.5">
        {rows.length === 0 && (
          <p className="rounded-lg border border-dashed px-4 py-6 text-center text-[13px] leading-relaxed text-muted-foreground">
            做完练习或编程题，这里会记录每个知识点的掌握情况。
          </p>
        )}
        {rows.map((m) => {
          const pct = Math.round(m.score * 100);
          return (
            <div key={`${m.profile_id}-${m.topic_id}`}>
              <div className="flex items-baseline gap-2">
                <span className="min-w-0 flex-1 truncate text-[14px]">{m.title || m.topic_id}</span>
                <span className="shrink-0 font-mono text-[12px] tabular-nums text-foreground-2">{pct}%</span>
              </div>
              <div className="mt-1.5 h-1.5 overflow-hidden rounded-full bg-muted">
                <div
                  className={cn("h-1.5 rounded-full", pct < 40 ? "bg-warn" : "bg-primary")}
                  style={{ width: `${Math.max(3, pct)}%` }}
                />
              </div>
            </div>
          );
        })}
      </div>

      {tips.length > 0 && view && (
        <div className="mt-3.5 shrink-0 rounded-lg bg-primary-soft p-3">
          <div className="flex items-center gap-[7px]">
            <Sparkles className="size-[15px] text-primary-deep" aria-hidden />
            <span className="text-[13px] font-semibold text-primary-deep">小灯的建议</span>
          </div>
          {tips.map((t) => (
            <button
              key={t}
              type="button"
              onClick={() => onStart(t, view.id)}
              className="mt-1 flex w-full items-center gap-2 rounded-lg px-2 py-1.5 text-left transition-colors hover:bg-card/70"
            >
              <span className="flex-1 text-[13px] leading-[1.5]">{t}</span>
              <ChevronRight className="size-[15px] shrink-0 text-foreground-2" aria-hidden />
            </button>
          ))}
        </div>
      )}

      <div className="mt-3 flex shrink-0 items-center gap-2">
        <button
          type="button"
          onClick={reset}
          disabled={rows.length === 0}
          className="inline-flex h-7 items-center gap-1.5 px-0.5 text-[12px] text-danger transition-opacity hover:opacity-80 disabled:opacity-40"
        >
          <RotateCcw className="size-3.5" aria-hidden />
          {confirmReset ? "确定要清空？再点一次" : "重置本学段记录"}
        </button>
        <span className="flex-1" />
        <span className="text-[12px] text-muted-foreground">记录按学段分开保存</span>
      </div>
    </div>
  );
}
