"use client";

// 图谱右栏：推荐路径（步号 + 节名 + 一句话理由，第一步带"去学这一节"）与兴趣偏好（空就不显示）。

import Link from "next/link";
import { EmptyNote, SectionHead } from "@/components/ui-kit";
import { lessonHref } from "@/lib/lesson";
import { cn } from "@/lib/utils";
import { StatusDot, StepBadge } from "./bits";
import { nodeLabel, type GraphData } from "./model";

export function PathCard({ data, selectedId, onPick }: { data: GraphData; selectedId: string | null; onPick: (id: string) => void }) {
  const steps = data.path.map((id) => data.byId.get(id)!).filter(Boolean);
  return (
    <section aria-labelledby="kg-path-title" className="panel flex flex-col gap-3 p-4">
      <SectionHead id="kg-path-title" title="推荐路径" count={steps.length ? `${steps.length} 步` : undefined} />
      {steps.length === 0 ? (
        <EmptyNote>本学段可学的知识点都掌握了，可以去挑战选学内容。</EmptyNote>
      ) : (
        <ol className="m-0 flex list-none flex-col p-0">
          {steps.map((n, i) => (
            <li key={n.id} className="relative flex gap-2.5 pb-3 last:pb-0">
              {i + 1 < steps.length && <span aria-hidden className="absolute bottom-0 left-[8px] top-[20px] w-[2px] bg-amber" />}
              <StepBadge n={i + 1} className="relative mt-[1px]" />
              <div className="flex min-w-0 flex-1 flex-col gap-1">
                <button
                  type="button"
                  onClick={() => onPick(n.id)}
                  aria-pressed={selectedId === n.id}
                  className={cn(
                    "flex cursor-pointer items-center gap-1.5 border-0 bg-transparent p-0 text-left text-[14px] text-ink hover:underline",
                    selectedId === n.id ? "font-bold" : "font-medium",
                  )}
                >
                  <StatusDot status={n.status} />
                  <span className="min-w-0">{nodeLabel(n)}</span>
                </button>
                {data.reasons[n.id] && <p className="m-0 text-[12px] leading-[1.6] text-ink-2">{data.reasons[n.id]}</p>}
                {i === 0 && (
                  <Link href={lessonHref(n.id)} className="btn btn-ink btn-sm mt-1 self-start no-underline hover:text-white">
                    去学这一节
                  </Link>
                )}
              </div>
            </li>
          ))}
        </ol>
      )}
    </section>
  );
}

export function InterestCard({ data, onPick }: { data: GraphData; onPick: (id: string) => void }) {
  const { topics, modalities } = data.interests;
  if (!topics.length && !modalities.length) return null;
  return (
    <section aria-label="兴趣偏好" className="panel flex flex-col gap-3 p-4">
      {topics.length > 0 && (
        <div className="flex flex-col gap-2">
          <SectionHead title="你最常问的方向" />
          <div className="flex flex-wrap gap-1.5">
            {topics.map((t, i) =>
              t.id ? (
                <button key={`${t.id}-${i}`} type="button" onClick={() => onPick(t.id!)} className="chip cursor-pointer border-0 hover:bg-amber-soft">
                  {t.label}
                </button>
              ) : (
                <span key={`${t.label}-${i}`} className="chip">
                  {t.label}
                </span>
              ),
            )}
          </div>
        </div>
      )}
      {modalities.length > 0 && (
        <div className="flex flex-col gap-2">
          <SectionHead title="最喜欢的学习方式" />
          <div className="flex flex-wrap gap-1.5">
            {modalities.map((m, i) => (
              <span key={m} className={cn("chip", i === 0 && "chip-amber")}>
                {m}
              </span>
            ))}
          </div>
        </div>
      )}
    </section>
  );
}
