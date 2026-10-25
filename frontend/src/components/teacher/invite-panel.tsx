"use client";

// 班级页的"学生邀请码"（阶段三 P3-2）：生成学生码（默认可用 300 次、不过期）→ 等宽大字显示 + 复制；
// 下面列本班已有的码（码 / 已用 / 上限 / 过期 / 状态 / 停用）。学生注册时填这个码，注册后自动是本班学生。
// 复制用 navigator.clipboard（公网是 HTTP，非安全上下文下可能不可用）：失败就选中码的文字，提示按 Ctrl C。

import { useCallback, useEffect, useRef, useState } from "react";
import { Check, Copy, KeyRound } from "lucide-react";
import { api, errorText, httpStatus, type Invite } from "@/lib/api";
import { fullDateTime } from "@/components/teacher/common";
import { cn } from "@/lib/utils";

/** 后端给的是不带时区的 UTC 时间（naive），补上 Z 再解析 */
function parseUtc(iso: string | null | undefined): Date | null {
  if (!iso) return null;
  const d = new Date(/[zZ]|[+-]\d\d:?\d\d$/.test(iso) ? iso : `${iso}Z`);
  return Number.isNaN(d.getTime()) ? null : d;
}

type InviteState = "ok" | "disabled" | "expired" | "used_up";

function inviteState(inv: Invite): InviteState {
  if (inv.disabled) return "disabled";
  const exp = parseUtc(inv.expires_at);
  if (exp && exp.getTime() <= Date.now()) return "expired";
  if (inv.remaining <= 0 || inv.used_count >= inv.max_uses) return "used_up";
  return "ok";
}

const STATE_LABEL: Record<InviteState, string> = { ok: "可用", disabled: "已停用", expired: "已过期", used_up: "已用完" };
const STATE_TAG: Record<InviteState, string> = {
  ok: "bg-success-soft text-success",
  disabled: "bg-muted text-muted-foreground",
  expired: "bg-muted text-muted-foreground",
  used_up: "bg-glow-soft text-glow-deep",
};

/** 选中某个元素里的文字（复制失败时的兜底） */
function selectText(el: HTMLElement | null) {
  if (!el) return;
  const range = document.createRange();
  range.selectNodeContents(el);
  const sel = window.getSelection();
  sel?.removeAllRanges();
  sel?.addRange(range);
}

async function copyText(text: string): Promise<boolean> {
  try {
    if (!navigator.clipboard?.writeText) return false;
    await navigator.clipboard.writeText(text);
    return true;
  } catch {
    return false;
  }
}

export function InvitePanel({ classId }: { classId: string }) {
  const [list, setList] = useState<Invite[] | null>(null);
  const [fresh, setFresh] = useState<Invite | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [unsupported, setUnsupported] = useState(false);
  const [copied, setCopied] = useState<string | null>(null);
  const [copyFail, setCopyFail] = useState(false);
  const codeRef = useRef<HTMLSpanElement>(null);

  const load = useCallback(async () => {
    try {
      setList(await api.teacher.listInvites(classId));
      setUnsupported(false);
    } catch (e) {
      if (httpStatus(e) === 404 || httpStatus(e) === 405) setUnsupported(true);
      else setError(errorText(e));
      setList([]);
    }
  }, [classId]);

  useEffect(() => {
    setList(null);
    setFresh(null);
    void load();
  }, [load]);

  const create = async () => {
    setBusy(true);
    setError(null);
    setCopyFail(false);
    try {
      const inv = await api.teacher.createInvite(classId, { max_uses: 300 });
      setFresh(inv);
      setCopied(null);
      await load();
    } catch (e) {
      setError(errorText(e));
    } finally {
      setBusy(false);
    }
  };

  const disable = async (inv: Invite) => {
    if (!window.confirm(`停用邀请码 ${inv.code}？停用后不能再用它注册，已经注册的学生不受影响。`)) return;
    setError(null);
    try {
      const updated = await api.teacher.disableInvite(inv.code);
      setList((l) => l?.map((x) => (x.code === updated.code ? updated : x)) ?? l);
      if (fresh?.code === updated.code) setFresh(updated);
    } catch (e) {
      setError(errorText(e));
    }
  };

  const copy = async (code: string, el: HTMLElement | null) => {
    const ok = await copyText(code);
    if (ok) {
      setCopied(code);
      setCopyFail(false);
      window.setTimeout(() => setCopied((c) => (c === code ? null : c)), 1800);
    } else {
      selectText(el);
      setCopyFail(true);
    }
  };

  return (
    <section aria-label="学生邀请码" className="flex flex-col gap-3 rounded-2xl border bg-card px-6 py-5">
      <div className="flex flex-wrap items-center gap-x-3 gap-y-2">
        <KeyRound className="size-[18px] text-foreground-2" aria-hidden />
        <h2 className="font-serif text-[18px] font-semibold">学生邀请码</h2>
        <span className="text-[13px] text-muted-foreground">学生注册时填这个码，注册后自动进本班</span>
        <span className="flex-1" />
        <button
          type="button"
          onClick={() => void create()}
          disabled={busy || unsupported}
          className="ink-button flex h-[38px] items-center gap-2 rounded-lg px-4 text-[14px] font-semibold hover:opacity-90 disabled:opacity-60"
        >
          {busy ? "正在生成…" : "生成学生邀请码"}
        </button>
      </div>

      {unsupported && <p className="text-[13px] text-muted-foreground">后端还没有邀请码接口，暂时只能用命令行 scripts.invite 生成。</p>}

      {fresh && (
        <div className="flex flex-wrap items-center gap-x-5 gap-y-3 rounded-xl border border-border-soft bg-background px-5 py-4">
          <div className="flex flex-col gap-1">
            <span className="text-[12.5px] text-muted-foreground">新生成的邀请码</span>
            <span ref={codeRef} className="select-all font-mono text-[30px] font-semibold leading-none tracking-[0.22em]">
              {fresh.code}
            </span>
          </div>
          <button
            type="button"
            onClick={() => void copy(fresh.code, codeRef.current)}
            className="flex h-[38px] items-center gap-1.5 rounded-lg border bg-card px-3.5 text-[14px] font-medium transition-colors hover:bg-muted"
          >
            {copied === fresh.code ? <Check className="size-4 text-success" aria-hidden /> : <Copy className="size-4" aria-hidden />}
            {copied === fresh.code ? "已复制" : "复制"}
          </button>
          <span className="font-mono text-[12.5px] text-muted-foreground">
            可用 {fresh.max_uses} 次 · {fresh.expires_at ? `${fullDateTime(parseUtc(fresh.expires_at)?.toISOString())} 过期` : "不过期"}
          </span>
          {copyFail && (
            <span role="status" className="basis-full text-[13px] text-glow-deep">
              浏览器不让自动复制，已选中邀请码，请按 Ctrl C 手动复制。
            </span>
          )}
        </div>
      )}

      {error && <p className="rounded-lg bg-danger-soft px-3 py-2 text-[13px] text-danger">{error}</p>}

      {list === null ? (
        <div className="h-16 rounded-xl shimmer" />
      ) : list.length === 0 ? (
        !unsupported && <p className="text-[13px] text-muted-foreground">还没有生成过邀请码。</p>
      ) : (
        <div className="overflow-x-auto">
          <table className="w-full border-collapse text-[13px]">
            <thead>
              <tr className="border-b text-left text-[12.5px] text-muted-foreground">
                <th className="py-1.5 pr-3 font-normal">邀请码</th>
                <th className="px-3 py-1.5 text-right font-normal">已用</th>
                <th className="px-3 py-1.5 text-right font-normal">上限</th>
                <th className="px-3 py-1.5 font-normal">过期</th>
                <th className="px-3 py-1.5 font-normal">生成时间</th>
                <th className="px-3 py-1.5 font-normal">状态</th>
                <th className="py-1.5 pl-3" />
              </tr>
            </thead>
            <tbody>
              {list.map((inv) => (
                <InviteRow key={inv.code} inv={inv} copied={copied === inv.code} onCopy={copy} onDisable={() => void disable(inv)} />
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}

function InviteRow({
  inv,
  copied,
  onCopy,
  onDisable,
}: {
  inv: Invite;
  copied: boolean;
  onCopy: (code: string, el: HTMLElement | null) => void;
  onDisable: () => void;
}) {
  const ref = useRef<HTMLSpanElement>(null);
  const state = inviteState(inv);
  const exp = parseUtc(inv.expires_at);
  const created = parseUtc(inv.created_at);
  return (
    <tr className={cn("border-b border-border-soft", state !== "ok" && "text-muted-foreground")}>
      <td className="py-1.5 pr-3">
        <span className="flex items-center gap-1.5">
          <span ref={ref} className={cn("select-all font-mono text-[14px] tracking-[0.12em]", state === "ok" && "font-semibold text-foreground")}>
            {inv.code}
          </span>
          {state === "ok" && (
            <button
              type="button"
              onClick={() => onCopy(inv.code, ref.current)}
              aria-label={`复制 ${inv.code}`}
              title="复制"
              className="flex size-[26px] items-center justify-center rounded-md text-muted-foreground transition-colors hover:bg-muted hover:text-foreground"
            >
              {copied ? <Check className="size-3.5 text-success" aria-hidden /> : <Copy className="size-3.5" aria-hidden />}
            </button>
          )}
        </span>
      </td>
      <td className="px-3 py-1.5 text-right font-mono">{inv.used_count}</td>
      <td className="px-3 py-1.5 text-right font-mono">{inv.max_uses}</td>
      <td className="px-3 py-1.5 font-mono text-[12px] whitespace-nowrap">{exp ? fullDateTime(exp.toISOString()) : "不过期"}</td>
      <td className="px-3 py-1.5 font-mono text-[12px] whitespace-nowrap">{created ? fullDateTime(created.toISOString()) : "—"}</td>
      <td className="px-3 py-1.5">
        <span className={cn("inline-flex h-6 items-center rounded-[6px] px-2 text-[12.5px] font-semibold whitespace-nowrap", STATE_TAG[state])}>
          {STATE_LABEL[state]}
        </span>
      </td>
      <td className="py-1.5 pl-3 text-right">
        {!inv.disabled && (
          <button
            type="button"
            onClick={onDisable}
            className="h-[28px] rounded-md border bg-card px-2.5 text-[12.5px] text-foreground-2 transition-colors hover:border-danger/40 hover:text-danger"
          >
            停用
          </button>
        )}
      </td>
    </tr>
  );
}
