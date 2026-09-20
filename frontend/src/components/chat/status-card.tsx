"use client";

import { useEffect, useState } from "react";
import { AlertTriangle, ArrowRight, Check, RotateCcw } from "lucide-react";
import type { WaitingStatus } from "@/store/chat";
import { EXPANDED_THRESHOLD, TIMEOUT_SECONDS } from "@/lib/waiting";
import { cn } from "@/lib/utils";

interface Props {
  status: WaitingStatus;
  onRetry: () => void;
  onAlternative: () => void;
  onOpenWorkspace?: () => void;
}

/**
 * 等待态卡片：
 * - 预计 < 20 s 只用单行状态；≥ 20 s 或有阶段信息才展开步骤 + 进度条。
 * - 进度 = min(90%, 已用 / 预计)；收到 artifact 跳 100%（store 标 done），300 ms 后收起。
 * - 超过 60 s 没结果给"再试一次 / 换个方式讲"；错误文案不出现技术细节。
 * 进度条与光点用暖光，不用学段主色。
 */
export function StatusCard({ status, onRetry, onAlternative, onOpenWorkspace }: Props) {
  const elapsed = useElapsed(status.startedAt, !status.done);
  const expected = status.expected;
  const timedOut = !status.done && elapsed >= TIMEOUT_SECONDS;
  const label = status.text.replace(/[…\.]+$/u, "");

  if (status.failed || timedOut) {
    return (
      <div className="mt-3 flex flex-wrap items-center gap-3 rounded-[calc(var(--radius)*0.8)] border border-danger/40 bg-danger/5 px-4 py-2.5 text-[14px]">
        <AlertTriangle className="size-4 shrink-0 text-danger" aria-hidden />
        <span className="flex-1">{status.failed ? "这次没做出来" : `等了 ${TIMEOUT_SECONDS} s 还没有结果`}</span>
        <button
          onClick={onRetry}
          className="inline-flex h-[30px] items-center gap-1.5 rounded-[calc(var(--radius)*0.8)] border bg-card px-3 text-[13px] font-medium hover:bg-muted"
        >
          <RotateCcw className="size-3.5" aria-hidden />
          再试一次
        </button>
        <button onClick={onAlternative} className="text-[13px] text-foreground-2 hover:text-foreground">
          换个方式讲
        </button>
      </div>
    );
  }

  if (status.done) {
    return (
      <div className="mt-3 flex items-center gap-2.5 rounded-[calc(var(--radius)*0.8)] bg-glow-soft px-4 py-2.5 text-[14px]">
        <span className="flex size-5 items-center justify-center rounded-full bg-glow-deep text-white">
          <Check className="size-3" aria-hidden />
        </span>
        <span className="flex-1">做好了，已在工作区打开</span>
        {onOpenWorkspace && (
          <button onClick={onOpenWorkspace} className="inline-flex items-center gap-1 text-[13px] text-glow-deep hover:underline">
            去看看
            <ArrowRight className="size-3.5" aria-hidden />
          </button>
        )}
      </div>
    );
  }

  const expanded = status.stages.length > 0 || (expected !== null && expected >= EXPANDED_THRESHOLD);
  if (!expanded) {
    return (
      <div className="mt-3 flex items-center gap-2.5 text-[14px]">
        <Dots />
        <span className="flex-1">{label}</span>
        {expected !== null && <span className="font-mono text-[12px] text-muted-foreground">约 {expected} s</span>}
      </div>
    );
  }

  const pct = expected ? Math.min(90, Math.round((elapsed / expected) * 100)) : null;
  return (
    <div className="mt-3 rounded-[calc(var(--radius)*0.8)] border bg-background px-4 py-3 text-[14px]">
      <div className="flex items-center gap-2.5">
        <Dots />
        <span className="flex-1 font-medium">
          {label}
          {status.detail && status.stageIndex >= 0 && <span className="ml-1.5 font-normal text-foreground-2">（{status.detail}）</span>}
        </span>
        <span className="font-mono text-[12px] text-muted-foreground">
          {expected !== null && <>约 {expected} s · </>}已用 {elapsed} s
        </span>
      </div>
      {status.stages.length > 0 && <Stages stages={status.stages} current={status.stageIndex} detail={status.detail} />}
      {pct !== null && (
        <div className="mt-3">
          <div className="mb-1.5 flex items-center justify-between text-[12px] text-muted-foreground">
            <span>进度按时间估算，到 90% 后等待完成</span>
            <span className="font-mono">{pct}%</span>
          </div>
          <div className="h-1.5 overflow-hidden rounded-full bg-muted" aria-hidden>
            <div className="h-full rounded-full bg-glow-deep transition-[width] duration-1000 ease-linear" style={{ width: `${pct}%` }} />
          </div>
        </div>
      )}
    </div>
  );
}

function Stages({ stages, current, detail }: { stages: string[]; current: number; detail?: string | null }) {
  return (
    <ol className="mt-3 flex items-start">
      {stages.map((name, i) => {
        const state = i < current ? "done" : i === current ? "current" : "pending";
        return (
          <li key={name} className="flex flex-1 items-start">
            <div className="flex min-w-[64px] flex-col items-center gap-1">
              <span
                className={cn(
                  "flex size-5 items-center justify-center rounded-full text-white",
                  state === "done" && "bg-success",
                  state === "current" && "bg-glow-deep ring-4 ring-glow-soft",
                  state === "pending" && "border-2 border-border bg-card",
                )}
                aria-hidden
              >
                {state === "done" && <Check className="size-3" />}
              </span>
              <span className={cn("text-[12.5px]", state === "pending" ? "text-muted-foreground" : "font-medium text-foreground")}>{name}</span>
              <span className="h-4 font-mono text-[11px] text-muted-foreground">
                {state === "current" ? detail || "进行中" : ""}
              </span>
            </div>
            {i < stages.length - 1 && (
              <span className={cn("mt-2.5 h-0.5 flex-1 rounded", i < current ? "bg-success" : "bg-border")} aria-hidden />
            )}
          </li>
        );
      })}
    </ol>
  );
}

function Dots() {
  return (
    <span className="glow-dots" aria-label="正在生成">
      <span />
      <span />
      <span />
    </span>
  );
}

function useElapsed(startedAt: number, running: boolean) {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    if (!running) return;
    const t = window.setInterval(() => setNow(Date.now()), 1000);
    return () => window.clearInterval(t);
  }, [running]);
  return Math.max(0, Math.round((now - startedAt) / 1000));
}
