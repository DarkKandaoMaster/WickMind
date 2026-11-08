"use client";

// 节点抽屉：桌面从右侧滑入（顶栏下方，宽 360），手机从底部弹出（带半透明遮罩）。
// 内容：模块 / 标题 / 深度标签 / 掌握度环 / 状态 / 推荐理由 / 先修（可点跳转）/ 后继 / "去学这一节"与"问小灯"（都去节页，节页右栏就是问小灯）。

import { useEffect, useRef, useState } from "react";
import Link from "next/link";
import { ProgressRing } from "@/components/catalog/progress-ring";
import { lessonHref } from "@/lib/lesson";
import { cn } from "@/lib/utils";
import { StatusDot, StepBadge } from "./bits";
import { STATUS_LABEL, neighbors, nodeLabel, type GNode, type GraphData } from "./model";

export function NodeDrawer({
  data,
  node,
  pathStep,
  onClose,
  onPick,
}: {
  data: GraphData;
  node: GNode;
  /** 推荐路径第几步（不在路径上为 undefined） */
  pathStep?: number;
  onClose: () => void;
  onPick: (id: string) => void;
}) {
  const [entered, setEntered] = useState(false);
  const head = useRef<HTMLHeadingElement>(null);

  useEffect(() => {
    const t = window.requestAnimationFrame(() => setEntered(true));
    return () => window.cancelAnimationFrame(t);
  }, []);

  useEffect(() => {
    head.current?.focus({ preventScroll: true });
  }, [node.id]);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);

  const { prereqs, next } = neighbors(data, node.id);
  const reason = data.reasons[node.id];
  const pct = Math.round(node.mastery * 100);
  const href = lessonHref(node.id);

  return (
    <>
      <div
        aria-hidden
        onClick={onClose}
        className={cn("fixed inset-0 z-[45] bg-ink/30 transition-opacity duration-150 md:hidden", entered ? "opacity-100" : "opacity-0")}
      />
      <aside
        role="dialog"
        aria-modal="false"
        aria-labelledby="kg-drawer-title"
        className={cn(
          "fixed z-[46] flex flex-col bg-panel shadow-[0_12px_32px_rgba(22,33,59,0.16)] transition-transform duration-150",
          "inset-x-0 bottom-0 max-h-[78dvh] rounded-t-xl border-t border-line",
          "md:inset-x-auto md:bottom-0 md:right-0 md:top-14 md:max-h-none md:w-[360px] md:rounded-none md:border-l md:border-t-0",
          entered ? "translate-y-0 md:translate-x-0" : "translate-y-full md:translate-x-full md:translate-y-0",
        )}
      >
        <div className="flex items-start gap-3 border-b border-line-soft px-5 pb-3 pt-4">
          <div className="flex min-w-0 flex-1 flex-col gap-1">
            <span className="truncate text-[12px] text-ink-2">{node.module_title || node.moduleShort}</span>
            <h2 id="kg-drawer-title" ref={head} tabIndex={-1} className="m-0 text-[20px] font-bold leading-snug outline-none">
              {node.number && <span className="mr-1.5 font-mono">{node.number}</span>}
              {node.title}
            </h2>
          </div>
          <button type="button" onClick={onClose} aria-label="关闭" title="关闭" className="btn btn-sm w-8 shrink-0 px-0">
            <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" aria-hidden>
              <path d="M6 6l12 12M18 6L6 18" />
            </svg>
          </button>
        </div>

        <div className="flex min-h-0 flex-1 flex-col gap-4 overflow-y-auto px-5 py-4">
          <div className="flex items-center gap-4">
            <ProgressRing value={node.mastery} size={64} stroke={5} label={`掌握度 ${pct}%`} />
            <div className="flex min-w-0 flex-col gap-1.5">
              <span className="flex items-center gap-1.5 text-[14px] font-bold">
                <StatusDot status={node.status} />
                {STATUS_LABEL[node.status]}
              </span>
              <span className="flex flex-wrap gap-1.5">
                {node.depth && <span className="chip chip-amber">{node.depth}</span>}
                {node.in_textbook && <span className="chip">本册</span>}
                {node.optional && <span className="chip chip-line">选学</span>}
              </span>
            </div>
          </div>

          {(reason || pathStep) && (
            <div className="flex gap-2 rounded-md bg-amber-soft px-3 py-2.5 text-[13px] leading-[1.6] text-amber-deep">
              {pathStep && <StepBadge n={pathStep} className="mt-0.5" />}
              <span>
                {pathStep ? `推荐路径第 ${pathStep} 步` : "小灯的建议"}
                {reason ? `：${reason}` : ""}
              </span>
            </div>
          )}

          <Relation title="先修" empty="没有先修，可以直接开始" items={prereqs} onPick={onPick} />
          <Relation title="学完可以接着学" empty="这是这条线的终点" items={next} onPick={onPick} />
        </div>

        <div className="flex gap-2 border-t border-line-soft px-5 py-3">
          <Link href={href} className="btn btn-ink flex-1 no-underline hover:text-white">
            去学这一节
          </Link>
          <Link href={href} className="btn flex-1 no-underline hover:text-ink">
            问小灯
          </Link>
        </div>
      </aside>
    </>
  );
}

function Relation({ title, empty, items, onPick }: { title: string; empty: string; items: GNode[]; onPick: (id: string) => void }) {
  return (
    <section className="flex flex-col gap-2">
      <h3 className="m-0 flex items-center gap-2 text-[13px] font-bold">
        {title}
        <span className="font-mono text-[12px] font-normal text-ink-2">{items.length}</span>
      </h3>
      {items.length === 0 ? (
        <p className="m-0 text-[12px] text-ink-2">{empty}</p>
      ) : (
        <ul className="m-0 flex list-none flex-col gap-1 p-0">
          {items.map((n) => (
            <li key={n.id}>
              <button
                type="button"
                onClick={() => onPick(n.id)}
                className="flex w-full cursor-pointer items-center gap-2 rounded-md border border-line bg-panel px-2.5 py-2 text-left text-[13px] text-ink transition-colors duration-150 hover:bg-chip"
              >
                <StatusDot status={n.status} />
                <span className="min-w-0 flex-1 truncate">{nodeLabel(n)}</span>
                <span className="font-mono text-[11px] text-ink-2">{Math.round(n.mastery * 100)}%</span>
              </button>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
