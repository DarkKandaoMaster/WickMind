"use client";

// 老师端共用件：权限空态（登录失效 / 非老师）、作业状态五色（标签 / 统计条）、页头、时间格式。
// 状态配色：已完成 = success、迟交 = warn、已逾期 = danger、进行中 = primary、未开始 = 边线灰。

import Link from "next/link";
import { ChevronLeft, GraduationCap } from "lucide-react";
import type { AssignmentStatus, AssignmentSummary } from "@/lib/api";
import { httpStatus } from "@/lib/api";
import { STATUS_LABEL } from "@/store/assignments";
import { cn } from "@/lib/utils";

export const STATUS_ORDER: AssignmentStatus[] = ["done", "late", "in_progress", "not_started", "overdue"];

/** 背景色 class（统计条分段 / 标签圆点） */
export const STATUS_BG: Record<AssignmentStatus, string> = {
  done: "bg-success",
  late: "bg-warn",
  overdue: "bg-danger",
  in_progress: "bg-primary",
  not_started: "bg-border",
};

const STATUS_TAG: Record<AssignmentStatus, string> = {
  done: "bg-success-soft text-success",
  late: "bg-glow-soft text-glow-deep",
  overdue: "bg-danger-soft text-danger",
  in_progress: "bg-primary-soft text-primary-deep",
  not_started: "bg-muted text-muted-foreground",
};

export function StatusTag({ status }: { status: AssignmentStatus }) {
  return (
    <span className={cn("inline-flex h-6 items-center rounded-[6px] px-2 text-[12.5px] font-semibold whitespace-nowrap", STATUS_TAG[status])}>
      {STATUS_LABEL[status] ?? status}
    </span>
  );
}

/** 完成统计条：五色分段（按人数比例）+ 下方图例数字 */
export function SummaryBar({ summary, compact }: { summary: AssignmentSummary; compact?: boolean }) {
  const total = summary.total || 0;
  return (
    <div className="flex min-w-0 flex-col gap-1.5">
      <div className="flex h-2 w-full overflow-hidden rounded-full bg-desk" role="img" aria-label={legendText(summary)}>
        {total > 0 &&
          STATUS_ORDER.map((k) =>
            summary[k] > 0 ? <span key={k} className={cn("h-full", STATUS_BG[k])} style={{ width: `${(summary[k] / total) * 100}%` }} /> : null,
          )}
      </div>
      <div className={cn("flex flex-wrap items-center gap-x-3 gap-y-0.5 text-[12px] text-muted-foreground", compact && "gap-x-2.5")}>
        {STATUS_ORDER.map((k) => (
          <span key={k} className={cn("flex items-center gap-1", summary[k] === 0 && "opacity-55")}>
            <span className={cn("size-2 rounded-full", STATUS_BG[k])} aria-hidden />
            {STATUS_LABEL[k]}
            <span className="font-mono text-foreground-2">{summary[k]}</span>
          </span>
        ))}
        <span className="font-mono">共 {total} 人</span>
      </div>
    </div>
  );
}

function legendText(s: AssignmentSummary): string {
  return STATUS_ORDER.map((k) => `${STATUS_LABEL[k]} ${s[k]}`).join("，") + `，共 ${s.total} 人`;
}

/** 接口错误 → 老师端空态文案（401 登录失效（lib/api.ts 会随即跳登录页）/ 403 非老师 / 404 不存在）；其它返回 null */
export function gateError(e: unknown): "anon" | "forbidden" | "missing" | null {
  const code = httpStatus(e);
  return code === 401 ? "anon" : code === 403 ? "forbidden" : code === 404 ? "missing" : null;
}

export function TeacherEmpty({ kind, message }: { kind: "anon" | "forbidden" | "missing" | "error"; message?: string }) {
  const text =
    kind === "anon"
      ? "登录已失效"
      : kind === "forbidden"
        ? "仅老师可用"
        : kind === "missing"
          ? "没有找到（可能不是你布置的，或已被删除）"
          : `加载失败：${message ?? ""}`;
  return (
    <main className="flex min-h-0 flex-1 items-center justify-center overflow-y-auto bg-desk p-10">
      <div className="flex w-[420px] max-w-full flex-col items-center gap-3 rounded-md bg-card px-10 py-12 text-center shadow-paper">
        <GraduationCap className="size-8 text-muted-foreground" aria-hidden />
        <p className="font-serif text-[20px] font-semibold">{text}</p>
        <p className="text-[13.5px] leading-[1.7] text-muted-foreground">
          {kind === "forbidden"
            ? "教学页面只对老师账号开放。学生请回到首页上课、做作业。"
            : kind === "anon"
              ? "正在跳转到登录页…"
              : ""}
        </p>
        <div className="mt-2 flex gap-2">
          {kind === "anon" ? (
            <Link href="/login" prefetch={false} className="ink-button flex h-[38px] items-center rounded-lg px-4 text-[14px] font-semibold">
              去登录
            </Link>
          ) : (
            <Link href="/" className="flex h-[38px] items-center rounded-lg border bg-card px-4 text-[14px] font-medium hover:bg-muted">
              回首页
            </Link>
          )}
        </div>
      </div>
    </main>
  );
}

/** 老师端页头：返回链接（可选）+ 衬线大标题 + 副标题 + 右侧操作 */
export function TeacherHeader({
  back,
  title,
  subtitle,
  children,
}: {
  back?: { href: string; label: string };
  title: React.ReactNode;
  subtitle?: React.ReactNode;
  children?: React.ReactNode;
}) {
  return (
    <header className="flex shrink-0 flex-col gap-2 px-12 pb-[22px] pt-[30px]">
      {back && (
        <Link
          href={back.href}
          className="-ml-1.5 flex h-[28px] w-fit items-center gap-1 rounded-[8px] pl-1 pr-2 text-[13px] text-foreground-2 transition-colors hover:bg-muted hover:text-foreground"
        >
          <ChevronLeft className="size-4" aria-hidden />
          {back.label}
        </Link>
      )}
      <div className="flex flex-wrap items-end gap-4">
        <div className="flex min-w-0 flex-1 flex-col gap-1.5">
          <h1 className="font-serif text-[32px] font-bold leading-tight">{title}</h1>
          {subtitle && <p className="text-[14px] text-muted-foreground">{subtitle}</p>}
        </div>
        {children && <div className="flex shrink-0 flex-wrap items-center gap-2">{children}</div>}
      </div>
    </header>
  );
}

/** 本地时间 "2026-10-29 08:00"；空串表示没有 */
export function fullDateTime(iso: string | null | undefined): string {
  if (!iso) return "";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return "";
  const p = (n: number) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())} ${p(d.getHours())}:${p(d.getMinutes())}`;
}

export const pctInt = (v: number | null | undefined) => (v == null ? "—" : `${Math.round(Math.max(0, Math.min(1, v)) * 100)}%`);

export const studentName = (s: { display_name: string | null; username: string }) => s.display_name || s.username;
