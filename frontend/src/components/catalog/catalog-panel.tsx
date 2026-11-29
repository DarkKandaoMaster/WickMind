"use client";

// 学段与教材选择面板（作业帮式三列）：左列学段（带年级说明）→ 中列版本 / 系列（按教材 short 分组：浙教版、人教版…；
// 义务教育只有"教学指南"一组）→ 右列册的"字封面"卡（课数与已收录课数）。点册 = 换学段 + 教材（store/learning.ts）。
// 手机宽度（< 768）改成三步纵向：选学段 → 选版本 → 选册，顶部有"上一步"。
// mode：popover = 顶栏弹层；first = 第一次进入的全屏选择（外层由 stage-chip.tsx 负责定位）。

import { useMemo, useState } from "react";
import type { CatalogStage, CatalogTextbook } from "@/lib/api";
import { Mascot } from "@/components/mascot";
import { TextbookCover } from "./textbook-cover";
import { FALLBACK_CATALOG } from "@/lib/stages";
import { seriesGroups, useCatalog } from "@/store/catalog";
import { useLearning } from "@/store/learning";
import { cn } from "@/lib/utils";

type Step = 1 | 2 | 3;

/** 面板的选择状态与动作（方格纸面板与游戏风面板 components/game/catalog-host.tsx 共用）：
 *  正在看的学段 → 版本分组 → 册；点册 = 换学段 + 教材并关面板；`pickDefault` = 先用 catalog 的默认学段与教材。 */
export function useCatalogPicker(onClose: () => void) {
  const catalog = useCatalog((s) => s.catalog) ?? FALLBACK_CATALOG;
  const fallback = useCatalog((s) => s.fallback);
  const currentStage = useLearning((s) => s.stageId);
  const currentTb = useLearning((s) => s.textbookId);
  const setStage = useLearning((s) => s.setStage);

  const [stageId, setStageId] = useState<string>(currentStage ?? catalog.default.stage);
  const stage: CatalogStage | null = catalog.stages.find((s) => s.id === stageId) ?? catalog.stages[0] ?? null;
  const groups = useMemo(() => seriesGroups(stage?.textbooks ?? []), [stage]);
  const [series, setSeries] = useState<string | null>(null);
  // 默认选中：当前教材所在的版本 → 第一组
  const group = groups.find((g) => g.short === series) ?? groups.find((g) => g.items.some((t) => t.id === currentTb)) ?? groups[0] ?? null;

  /** 换正在看的学段；返回该学段的版本组数（手机分步用） */
  const pickStage = (id: string): number => {
    setStageId(id);
    setSeries(null);
    const st = catalog.stages.find((s) => s.id === id);
    return seriesGroups(st?.textbooks ?? []).length;
  };

  const commit = (tb: CatalogTextbook | null) => {
    if (!stage) return;
    void setStage(stage.id, tb?.id ?? null);
    onClose();
  };

  const defaultStage = catalog.stages.find((s) => s.id === catalog.default.stage) ?? null;
  const pickDefault = () => {
    if (!defaultStage) return;
    void setStage(defaultStage.id, catalog.default.textbook || null);
    onClose();
  };

  return { catalog, fallback, currentStage, currentTb, stage, groups, group, setSeries, pickStage, commit, defaultStage, pickDefault };
}

export function CatalogPanel({ mode, onClose }: { mode: "popover" | "first"; onClose: () => void }) {
  const { catalog, fallback, currentStage, currentTb, stage, groups, group, setSeries, pickStage: pick, commit, defaultStage, pickDefault } =
    useCatalogPicker(onClose);
  const [step, setStep] = useState<Step>(1);

  const pickStage = (id: string) => {
    const n = pick(id);
    setStep(n > 1 ? 2 : 3);
  };

  const first = mode === "first";
  const stepTitle = step === 1 ? "选学段" : step === 2 ? `${stage?.name ?? ""} · 选版本` : `${stage?.name ?? ""}${group ? ` · ${group.short}` : ""} · 选册`;

  return (
    <div className={cn("flex min-h-0 flex-col", first ? "gap-5" : "gap-0")}>
      {first && (
        <div className="flex items-center gap-3">
          <Mascot size={36} />
          <div className="flex min-w-0 flex-col gap-1">
            <h2 className="m-0 text-[20px] font-bold md:text-[24px]">你在哪个学段？用的是哪本教材？</h2>
            <p className="m-0 text-[13px] text-ink-2">选好以后，目录、讲解深度和练习都按这本教材来。之后在顶栏随时可以换。</p>
          </div>
        </div>
      )}

      <div className={cn("panel flex min-h-0 flex-col overflow-hidden", !first && "border-0")}>
        {/* 手机：步骤标题 + 上一步 */}
        <div className="flex h-11 shrink-0 items-center gap-2 border-b border-line-soft px-3 md:hidden">
          {step > 1 && (
            <button type="button" onClick={() => setStep(step === 3 && groups.length > 1 ? 2 : 1)} className="btn btn-sm px-2.5">
              ‹ 上一步
            </button>
          )}
          <span className="min-w-0 flex-1 truncate text-[14px] font-medium">{stepTitle}</span>
          <span className="font-mono text-[12px] text-ink-2">{step} / 3</span>
        </div>

        <div className="grid min-h-0 flex-1 grid-rows-[minmax(0,1fr)] md:grid-cols-[208px_216px_minmax(0,1fr)]">
          {/* 左列：学段 */}
          <section aria-label="学段" className={cn("flex-col gap-1 overflow-y-auto border-line-soft p-2 md:flex md:border-r", step === 1 ? "flex" : "hidden")}>
            <ColumnHead>学段</ColumnHead>
            {catalog.stages.map((s) => {
              const on = s.id === stage?.id;
              return (
                <button
                  key={s.id}
                  type="button"
                  aria-pressed={on}
                  onClick={() => pickStage(s.id)}
                  className={cn(
                    "flex min-h-12 cursor-pointer items-center justify-between gap-2 rounded-md border-0 px-3 py-2 text-left transition-colors",
                    on ? "bg-ink text-white" : "bg-transparent text-ink hover:bg-chip",
                  )}
                >
                  <span className="flex min-w-0 flex-col leading-tight">
                    <span className="text-[15px] font-medium">{s.name}</span>
                    <span className={cn("text-[12px]", on ? "text-on-ink-2" : "text-ink-2")}>{s.grades}</span>
                  </span>
                  {s.id === currentStage && <span className={cn("chip", on ? "bg-on-ink-line text-white" : "chip-amber")}>当前</span>}
                </button>
              );
            })}
          </section>

          {/* 中列：版本 / 系列 */}
          <section aria-label="版本" className={cn("flex-col gap-1 overflow-y-auto border-line-soft p-2 md:flex md:border-r", step === 2 ? "flex" : "hidden")}>
            <ColumnHead>版本</ColumnHead>
            {groups.length === 0 && (
              <p className="m-0 px-3 py-2 text-[13px] text-ink-2">{fallback ? "教材目录还没加载出来，可以先只选学段。" : "这个学段还没有收录教材。"}</p>
            )}
            {groups.map((g) => {
              const on = g.short === group?.short;
              return (
                <button
                  key={g.short}
                  type="button"
                  aria-pressed={on}
                  onClick={() => {
                    setSeries(g.short);
                    setStep(3);
                  }}
                  className={cn(
                    "relative flex min-h-12 cursor-pointer flex-col justify-center gap-0.5 rounded-md border-0 px-3 py-2 text-left transition-colors",
                    on ? "bg-chip text-ink" : "bg-transparent text-ink hover:bg-chip",
                  )}
                >
                  {on && <span aria-hidden className="absolute inset-y-2 left-0 w-[3px] rounded-full bg-amber" />}
                  <span className="flex items-center gap-2 text-[14px] font-medium">
                    {g.short}
                    <span className="font-mono text-[12px] font-normal text-ink-2">{g.items.length} 册</span>
                  </span>
                  <span className="truncate text-[12px] text-ink-2">{g.publisher || g.series}</span>
                </button>
              );
            })}
          </section>

          {/* 右列：册（字封面） */}
          <section aria-label="册" className={cn("min-h-0 flex-col gap-3 overflow-y-auto p-3 md:flex md:p-4", step === 3 ? "flex" : "hidden")}>
            <ColumnHead>{group ? `${group.short} · ${group.series}` : "册"}</ColumnHead>
            {group ? (
              <div className="grid grid-cols-[repeat(auto-fill,minmax(124px,1fr))] gap-3">
                {group.items.map((tb) => {
                  const on = tb.id === currentTb;
                  return (
                    <button
                      key={tb.id}
                      type="button"
                      onClick={() => commit(tb)}
                      aria-label={`${tb.short} ${tb.volume} ${tb.title}`}
                      className={cn(
                        "group flex cursor-pointer flex-col gap-2 rounded-lg border bg-panel p-2 text-left transition-[transform,box-shadow] hover:-translate-y-px hover:shadow-[0_4px_12px_rgba(22,33,59,0.12)]",
                        on ? "border-ink" : "border-line",
                      )}
                    >
                      <TextbookCover title={tb.title} volume={tb.volume} short={tb.short} color={tb.cover_color} />
                      <span className="flex flex-col gap-0.5 px-0.5">
                        <span className="flex items-center gap-1.5 text-[13px] font-medium text-ink">
                          <span className="truncate">{tb.volume}</span>
                          {on && <span className="chip chip-amber shrink-0 px-1.5">当前</span>}
                        </span>
                        <span className="font-mono text-[11px] text-ink-2">
                          {tb.lessons} 课 · 已收录 {tb.mapped_lessons}
                        </span>
                      </span>
                    </button>
                  );
                })}
              </div>
            ) : (
              <div className="flex flex-col items-start gap-3">
                <p className="m-0 text-[13px] text-ink-2">先按学段进入，教材可以之后再选。</p>
                <button type="button" className="btn btn-ink" onClick={() => commit(null)}>
                  就用{stage?.name ?? "这个学段"}
                </button>
              </div>
            )}
          </section>
        </div>
      </div>

      {first && defaultStage && (
        <div className="flex flex-wrap items-center justify-end gap-3 text-[13px] text-ink-2">
          还不确定？
          <button
            type="button"
            className="btn btn-sm"
            onClick={pickDefault}
          >
            先用默认（{defaultStage.name}）
          </button>
        </div>
      )}
    </div>
  );
}

function ColumnHead({ children }: { children: React.ReactNode }) {
  return <div className="hidden px-3 pb-1 pt-1.5 text-[12px] font-medium tracking-[0.08em] text-ink-2 md:block">{children}</div>;
}
