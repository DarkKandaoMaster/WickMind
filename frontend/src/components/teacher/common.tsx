"use client";

// 老师端共用件（方格纸）：权限空态（登录失效 / 非老师）、作业状态（芯片 / 统计条）、页头、班级切换与新建、时间格式。
// 状态配色：已完成 = ok、迟交 = 琥珀深、已逾期 = bad、进行中 = 琥珀、未开始 = track 灰。

import { useState } from "react";
import Link from "next/link";
import type { AssignmentStatus, AssignmentSummary, ClassInfo } from "@/lib/api";
import { api, errorText, httpStatus } from "@/lib/api";
import { PageHead } from "@/components/ui-kit";
import { STATUS_LABEL } from "@/store/assignments";
import { cn } from "@/lib/utils";

export const STATUS_ORDER: AssignmentStatus[] = ["done", "late", "in_progress", "not_started", "overdue"];

/** 背景色 class（统计条分段 / 图例圆点） */
export const STATUS_BG: Record<AssignmentStatus, string> = {
  done: "bg-ok",
  late: "bg-amber-deep",
  overdue: "bg-bad",
  in_progress: "bg-amber",
  not_started: "bg-btn-line",
};

const STATUS_CHIP: Record<AssignmentStatus, string> = {
  done: "chip bg-ok-soft text-ok",
  late: "chip chip-amber",
  overdue: "chip bg-bad-soft text-bad",
  in_progress: "chip chip-amber",
  not_started: "chip chip-line text-ink-2",
};

export function StatusTag({ status }: { status: AssignmentStatus }) {
  return <span className={cn(STATUS_CHIP[status], "whitespace-nowrap")}>{STATUS_LABEL[status] ?? status}</span>;
}

/** 完成统计条：分段（按人数比例）+ 下方图例数字 */
export function SummaryBar({ summary, compact }: { summary: AssignmentSummary; compact?: boolean }) {
  const total = summary.total || 0;
  return (
    <div className="flex min-w-0 flex-col gap-1.5">
      <div className="flex h-1.5 w-full overflow-hidden rounded-[3px] bg-track" role="img" aria-label={legendText(summary)}>
        {total > 0 &&
          STATUS_ORDER.map((k) =>
            summary[k] > 0 ? <span key={k} className={cn("h-full", STATUS_BG[k])} style={{ width: `${(summary[k] / total) * 100}%` }} /> : null,
          )}
      </div>
      <div className={cn("flex flex-wrap items-center gap-x-3 gap-y-0.5 text-[12px] text-ink-2", compact && "gap-x-2.5")}>
        {STATUS_ORDER.map((k) => (
          <span key={k} className={cn("flex items-center gap-1", summary[k] === 0 && "opacity-55")}>
            <span className={cn("size-2 rounded-full", STATUS_BG[k])} aria-hidden />
            {STATUS_LABEL[k]}
            <span className="font-mono text-ink">{summary[k]}</span>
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
    <main className="flex flex-1 items-start justify-center p-6 md:p-10">
      <div className="panel flex w-[420px] max-w-full flex-col items-center gap-3 px-8 py-10 text-center">
        <p className="m-0 text-[18px] font-bold">{text}</p>
        <p className="m-0 text-[13px] leading-[1.7] text-ink-2">
          {kind === "forbidden" ? "老师端页面只对老师账号开放。学生请回到首页上课、做作业。" : kind === "anon" ? "正在跳转到登录页…" : ""}
        </p>
        {kind === "anon" ? (
          <Link href="/login" prefetch={false} className="btn btn-ink no-underline">
            去登录
          </Link>
        ) : (
          <Link href="/" className="btn no-underline">
            回首页
          </Link>
        )}
      </div>
    </main>
  );
}

/** 老师端页头：返回链接（可选）+ PageHead */
export function TeacherHeader({
  back,
  kicker,
  title,
  subtitle,
  children,
}: {
  back?: { href: string; label: string };
  kicker?: React.ReactNode;
  title: React.ReactNode;
  subtitle?: React.ReactNode;
  children?: React.ReactNode;
}) {
  return (
    <div className="flex flex-col gap-2">
      {back && (
        <Link href={back.href} className="w-fit text-[13px] text-ink-2 no-underline">
          ‹ {back.label}
        </Link>
      )}
      <PageHead kicker={kicker} title={title} sub={subtitle} actions={children} />
    </div>
  );
}

/** 班级切换（芯片一排，当前 = 墨色）；只有一个班时也显示，方便确认 */
export function ClassPicker({ classes, value, onPick }: { classes: ClassInfo[]; value: string | null; onPick: (id: string) => void }) {
  if (!classes.length) return null;
  return (
    <div role="tablist" aria-label="班级" className="flex flex-wrap gap-1.5">
      {classes.map((c) => {
        const on = c.id === value;
        return (
          <button
            key={c.id}
            type="button"
            role="tab"
            aria-selected={on}
            onClick={() => !on && onPick(c.id)}
            className={cn(
              "inline-flex h-8 cursor-pointer items-center gap-1.5 rounded-md border px-3 text-[13px] font-[inherit]",
              on ? "border-ink bg-ink text-white" : "border-btn-line bg-panel text-ink hover:border-ink",
            )}
          >
            {c.name}
            <span className={cn("font-mono text-[12px]", on ? "text-on-ink-2" : "text-ink-2")}>{c.student_count}</span>
          </button>
        );
      })}
    </div>
  );
}

/** 新建班级（一行输入 + 按钮） */
export function NewClassForm({ onCreated, autoFocus }: { onCreated: (c: ClassInfo) => void; autoFocus?: boolean }) {
  const [name, setName] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const submit = async () => {
    const n = name.trim();
    if (!n || busy) return;
    setBusy(true);
    setErr(null);
    try {
      const c = await api.teacher.classes.create(n);
      setName("");
      onCreated(c);
    } catch (e) {
      setErr(errorText(e));
    } finally {
      setBusy(false);
    }
  };
  return (
    <form
      className="flex flex-col gap-2"
      onSubmit={(e) => {
        e.preventDefault();
        void submit();
      }}
    >
      <div className="flex gap-2">
        <input
          autoFocus={autoFocus}
          value={name}
          onChange={(e) => setName(e.target.value)}
          placeholder="新班级名"
          maxLength={50}
          aria-label="新班级名"
          className="field h-9 min-w-0 flex-1"
        />
        <button type="submit" disabled={!name.trim() || busy} className="btn btn-ink btn-sm">
          新建班级
        </button>
      </div>
      {err && <span className="text-[12px] text-bad">{err}</span>}
    </form>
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

/** 热力格颜色（琥珀深浅）：没数据 = line-soft，<40% 最浅 … ≥80% 琥珀 */
export function heatColor(v: number | null | undefined): string {
  if (v == null) return "#EEF1F5";
  if (v < 0.4) return "#FBEFD6";
  if (v < 0.6) return "#F3D59A";
  if (v < 0.8) return "#E8B85E";
  return "#D9962B";
}
