"use client";

// 和小灯实时语音通话：问小灯面板（aside / sheet / page）头部的"通话"按钮 + 盖在面板上的通话层。
// 通话层：小灯（听 listening / 想 thinking / 说 speaking 张嘴）+ 状态一行 + 实时字幕（双方转写，小灯的话下面挂出处）
// + 时长 + 静音 / 打断 / 挂断。挂断后后端已把转写写进本会话，这里 reload 一下文字对话就接上了。
// 通话逻辑在 lib/realtime.ts（RealtimeCall）；实例在点击时创建（iOS 只认手势里建的 AudioContext），由面板持有。

import { useEffect, useRef, useState } from "react";
import { Hand, Mic, MicOff, Phone, PhoneOff } from "lucide-react";
import { Mascot, type MascotState } from "@/components/mascot";
import { Citations } from "@/components/chat/citations";
import { RealtimeCall, callBlockedReason, type CallPhase, type CallSnapshot } from "@/lib/realtime";
import { useChat } from "@/store/chat";
import { cn } from "@/lib/utils";

const PHASE: Record<CallPhase, { mascot: MascotState; label: string }> = {
  connecting: { mascot: "thinking", label: "正在接通…" },
  listening: { mascot: "listening", label: "请说话，小灯在听" },
  user: { mascot: "listening", label: "在听你说…" },
  thinking: { mascot: "thinking", label: "小灯在想…" },
  searching: { mascot: "thinking", label: "小灯在翻课本…" },
  speaking: { mascot: "speaking", label: "小灯在说话，直接开口就能打断" },
  ended: { mascot: "idle", label: "通话已结束" },
  error: { mascot: "idle", label: "通话没接通" },
};

const mmss = (sec: number) => `${Math.floor(sec / 60)}:${String(Math.floor(sec % 60)).padStart(2, "0")}`;

/** 这个页面能不能打电话（SSR 阶段按"能"，挂载后再判）；能打返回 null */
export function useCallBlocked(): string | null {
  const [reason, setReason] = useState<string | null>(null);
  useEffect(() => setReason(callBlockedReason()), []);
  return reason;
}

/** 面板头部的"通话"按钮：不能打（非 https 等）时不真禁用，点了显示原因（手机上没有悬停提示） */
export function CallButton({ blocked, disabled, onStart, onBlocked }: {
  blocked: string | null;
  disabled?: boolean;
  onStart: () => void;
  onBlocked: (reason: string) => void;
}) {
  return (
    <button
      type="button"
      aria-label="和小灯通话"
      title={blocked ?? "和小灯通话"}
      aria-disabled={!!blocked || disabled}
      disabled={disabled}
      onClick={() => (blocked ? onBlocked(blocked) : onStart())}
      className={cn("btn btn-sm shrink-0 gap-1.5", blocked && "text-ink-2 opacity-60")}
    >
      <Phone className="size-3.5" aria-hidden />
      通话
    </button>
  );
}

function useSnapshot(call: RealtimeCall): CallSnapshot {
  const [snap, setSnap] = useState<CallSnapshot>(call.snapshot);
  useEffect(() => call.subscribe(setSnap), [call]);
  return snap;
}

function useNow(active: boolean): number {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    if (!active) return;
    const t = window.setInterval(() => setNow(Date.now()), 500);
    return () => window.clearInterval(t);
  }, [active]);
  return now;
}

export function CallOverlay({ call, onClose, compact }: { call: RealtimeCall; onClose: () => void; compact?: boolean }) {
  const snap = useSnapshot(call);
  const live = snap.phase !== "ended" && snap.phase !== "error";
  const now = useNow(live && !!snap.startedAt);
  const listRef = useRef<HTMLDivElement>(null);
  const closing = useRef(false);

  // 字幕滚到底
  useEffect(() => {
    const el = listRef.current;
    if (el) el.scrollTop = el.scrollHeight;
  }, [snap.lines]);

  // 结束：把通话转写拉进文字对话；正常挂断稍等一下自动收起，出错留着让学生看原因
  useEffect(() => {
    if (snap.phase !== "ended" && snap.phase !== "error") return;
    if (snap.saved > 0 || snap.lines.length > 0) void useChat.getState().reload().catch(() => undefined);
    if (snap.phase === "ended" && !closing.current) {
      closing.current = true;
      const t = window.setTimeout(onClose, 1200);
      return () => window.clearTimeout(t);
    }
  }, [snap.phase, snap.saved, snap.lines.length, onClose]);

  const meta = PHASE[snap.phase];
  const label =
    snap.phase === "error"
      ? snap.error ?? meta.label
      : snap.phase === "ended"
        ? snap.endMessage ?? meta.label
        : snap.muted && (snap.phase === "listening" || snap.phase === "user")
          ? "已静音，小灯听不到你"
          : meta.label;
  const elapsed = snap.startedAt ? Math.max(0, (now - snap.startedAt) / 1000) : 0;
  const left = snap.maxSeconds ? snap.maxSeconds - elapsed : Infinity;

  return (
    <div
      role="dialog"
      aria-label="和小灯通话"
      className="fade-in absolute inset-0 z-20 flex min-h-0 flex-col rounded-[inherit] bg-panel"
    >
      <div className={cn("flex shrink-0 items-center gap-2 border-b border-line-soft px-4", compact ? "py-2.5" : "py-3.5")}>
        <Phone className="size-4 text-ink-2" aria-hidden />
        <span className="text-[14px] font-bold">和小灯通话</span>
        {snap.startedAt && live && (
          <span className={cn("ml-auto font-mono text-[13px]", left <= 60 ? "text-amber-deep" : "text-ink-2")} aria-live="off">
            {left <= 60 ? `还剩 ${mmss(Math.max(0, left))}` : mmss(elapsed)}
          </span>
        )}
      </div>

      <div className={cn("flex shrink-0 flex-col items-center gap-2", compact ? "pb-2 pt-3" : "pb-3 pt-6")}>
        <Mascot size={compact ? 56 : 88} state={meta.mascot} decorative={false} />
        <p className={cn("m-0 px-4 text-center text-[13px]", snap.phase === "error" ? "text-bad" : "text-ink-2")} aria-live="polite">
          {label}
        </p>
        {snap.notice && live && <p className="m-0 rounded-full bg-amber-soft px-3 py-0.5 text-[12px] text-ink">{snap.notice}</p>}
      </div>

      <div ref={listRef} className="flex min-h-0 flex-1 flex-col gap-2.5 overflow-y-auto px-4 pb-3 text-[14px] leading-[1.7]" aria-live="polite">
        {snap.lines.length === 0 && live && (
          <p className="m-0 mt-2 text-center text-[12px] text-ink-2">说话就行，不用按按钮；双方说的话会显示在这里。</p>
        )}
        {snap.lines.map((l) =>
          l.role === "user" ? (
            <div key={l.id} className="max-w-[85%] self-end whitespace-pre-wrap break-words rounded-[10px_10px_2px_10px] bg-chip px-3 py-2">
              {l.text || <span className="text-ink-2">…</span>}
            </div>
          ) : (
            <div key={l.id} className="flex max-w-[95%] flex-col gap-1">
              <div className="whitespace-pre-wrap break-words">
                {l.text || <span className="text-ink-2">…</span>}
                {l.interrupted && <span className="text-ink-2">……</span>}
              </div>
              {!!l.citations?.length && <Citations citations={l.citations} />}
            </div>
          ),
        )}
      </div>

      <div className={cn("flex shrink-0 items-center justify-center gap-3 border-t border-line-soft px-4", compact ? "py-2.5" : "py-3.5")}>
        {live ? (
          <>
            <button
              type="button"
              onClick={() => call.setMuted(!snap.muted)}
              aria-pressed={snap.muted}
              disabled={snap.phase === "connecting"}
              className="btn btn-lg gap-1.5 disabled:opacity-50"
            >
              {snap.muted ? <MicOff className="size-4" aria-hidden /> : <Mic className="size-4" aria-hidden />}
              {snap.muted ? "取消静音" : "静音"}
            </button>
            {snap.phase === "speaking" && (
              <button type="button" onClick={() => call.interrupt()} className="btn btn-lg gap-1.5">
                <Hand className="size-4" aria-hidden />
                打断
              </button>
            )}
            <button
              type="button"
              onClick={() => call.hangup()}
              className="btn btn-lg btn-ink gap-1.5"
            >
              <PhoneOff className="size-4" aria-hidden />
              挂断
            </button>
          </>
        ) : (
          <button type="button" onClick={onClose} className="btn btn-lg">
            回到文字对话
          </button>
        )}
      </div>
    </div>
  );
}
