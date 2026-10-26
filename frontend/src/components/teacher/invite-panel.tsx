"use client";

// 班级页的"学生邀请码"（TeacherClass.dc.html）：当前可用的学生码等宽大字（整段可选中，点一下就全选）
// + "剩余 x 次 · YYYY-MM-DD 失效" + 「复制」按钮（只在 HTTPS / localhost 等安全上下文、有剪贴板接口时出现；
// 旧地址 http://…:3000 没有剪贴板接口，退回"选中后 Ctrl C 复制"提示）
// + 「再生成一个」「停用」；下面折叠列出本班其它码（已停用 / 过期 / 用完）。学生注册时填这个码，注册后自动进本班。

import { useCallback, useEffect, useState } from "react";
import { api, errorText, httpStatus, type Invite } from "@/lib/api";
import { fullDateTime } from "@/components/teacher/common";
import { Skeleton } from "@/components/ui-kit";
import { cn } from "@/lib/utils";
import { copyText, useCanCopy } from "@/lib/clipboard";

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

/** 点一下码就整段选中（方便 Ctrl C） */
function selectAll(el: HTMLElement) {
  const range = document.createRange();
  range.selectNodeContents(el);
  const sel = window.getSelection();
  sel?.removeAllRanges();
  sel?.addRange(range);
}

export function InvitePanel({ classId }: { classId: string }) {
  const [list, setList] = useState<Invite[] | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [unsupported, setUnsupported] = useState(false);
  const [showAll, setShowAll] = useState(false);
  const canCopy = useCanCopy();
  const [copied, setCopied] = useState<string | null>(null);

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
    void load();
  }, [load]);

  const create = async () => {
    setBusy(true);
    setError(null);
    try {
      await api.teacher.createInvite(classId, { max_uses: 300 });
      await load();
    } catch (e) {
      setError(errorText(e));
    } finally {
      setBusy(false);
    }
  };

  const copy = async (code: string) => {
    if (await copyText(code)) {
      setCopied(code);
      setTimeout(() => setCopied((c) => (c === code ? null : c)), 1500);
    }
  };

  const disable = async (inv: Invite) => {
    if (!window.confirm(`停用邀请码 ${inv.code}？停用后不能再用它注册，已经注册的学生不受影响。`)) return;
    setError(null);
    try {
      const updated = await api.teacher.disableInvite(inv.code);
      setList((l) => l?.map((x) => (x.code === updated.code ? updated : x)) ?? l);
    } catch (e) {
      setError(errorText(e));
    }
  };

  // 当前码 = 最新创建的可用码
  const usable = (list ?? []).filter((x) => inviteState(x) === "ok").sort((a, b) => (b.created_at ?? "").localeCompare(a.created_at ?? ""));
  const cur = usable[0] ?? null;
  const others = (list ?? []).filter((x) => x.code !== cur?.code);
  const exp = cur ? parseUtc(cur.expires_at) : null;

  return (
    <section aria-label="学生邀请码" className="panel flex flex-col gap-3 px-5 py-4">
      <div className="flex flex-wrap items-center gap-x-6 gap-y-3">
        <div className="flex flex-col gap-1">
          <span className="text-[12px] tracking-[0.04em] text-ink-2">学生邀请码</span>
          {list === null ? (
            <Skeleton className="h-9 w-48" />
          ) : unsupported ? (
            <span className="text-[13px] text-ink-2">后端还没有邀请码接口</span>
          ) : cur ? (
            <span
              className="cursor-text select-all font-mono text-[28px] font-medium leading-tight tracking-[0.12em]"
              title={canCopy ? "点一下全选" : "点一下全选，再按 Ctrl C 复制"}
              onClick={(e) => selectAll(e.currentTarget)}
            >
              {cur.code}
            </span>
          ) : (
            <span className="text-[14px] text-ink-2">还没有可用的学生码</span>
          )}
        </div>
        {cur && (
          <div className="flex flex-col gap-1 text-[13px]">
            <span className="font-mono text-ink-2">
              剩余 {cur.remaining} 次 · {exp ? `${fullDateTime(exp.toISOString()).slice(0, 10)} 失效` : "不过期"}
            </span>
            <span className="text-[12px] text-ink-2">
              {canCopy ? "复制后发到班级群" : "选中后 Ctrl C 复制，发到班级群"}；学生注册时填这个码，注册后自动进本班。
            </span>
          </div>
        )}
        {!unsupported && list !== null && (
          <div className="ml-auto flex gap-2">
            {cur && canCopy && (
              <button type="button" className={cn("btn btn-sm", copied === cur.code && "text-ok")} onClick={() => void copy(cur.code)}>
                {copied === cur.code ? "已复制" : "复制"}
              </button>
            )}
            <button type="button" className={cn("btn btn-sm", !cur && "btn-ink")} disabled={busy} onClick={() => void create()}>
              {busy ? "生成中…" : cur ? "再生成一个" : "生成学生邀请码"}
            </button>
            {cur && (
              <button type="button" className="btn btn-sm" onClick={() => void disable(cur)}>
                停用
              </button>
            )}
          </div>
        )}
      </div>
      {error && <p className="m-0 text-[12px] text-bad">{error}</p>}
      {others.length > 0 && (
        <div className="border-t border-line-soft pt-2.5">
          <button type="button" className="cursor-pointer border-0 bg-transparent p-0 text-[12px] text-ink-2" onClick={() => setShowAll((v) => !v)}>
            {showAll ? "收起" : `本班其它 ${others.length} 个码`} {showAll ? "▴" : "▾"}
          </button>
          {showAll && (
            <table className="mt-2 w-full border-collapse text-[13px]">
              <thead>
                <tr className="text-left text-[12px] text-ink-2">
                  <th className="py-1.5 font-medium">码</th>
                  <th className="py-1.5 font-medium">已用 / 上限</th>
                  <th className="py-1.5 font-medium">创建</th>
                  <th className="py-1.5 font-medium">状态</th>
                  <th className="py-1.5" />
                </tr>
              </thead>
              <tbody>
                {others.map((inv) => {
                  const st = inviteState(inv);
                  return (
                    <tr key={inv.code} className="border-t border-line-soft">
                      <td className="select-all py-1.5 font-mono tracking-[0.08em]">{inv.code}</td>
                      <td className="py-1.5 font-mono text-ink-2">
                        {inv.used_count} / {inv.max_uses}
                      </td>
                      <td className="py-1.5 font-mono text-[12px] text-ink-2">{fullDateTime(parseUtc(inv.created_at)?.toISOString())}</td>
                      <td className="py-1.5">
                        <span className={st === "ok" ? "chip bg-ok-soft text-ok" : "chip chip-line text-ink-2"}>{STATE_LABEL[st]}</span>
                      </td>
                      <td className="py-1.5 text-right">
                        {st === "ok" && (
                          <button type="button" className="btn btn-sm" onClick={() => void disable(inv)}>
                            停用
                          </button>
                        )}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          )}
        </div>
      )}
    </section>
  );
}
