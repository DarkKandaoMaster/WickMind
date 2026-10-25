// 课程包只有一个 profile；颜色全站一套（globals.css 的方格纸 token）。
// 这里放模态的展示名、图标，以及产物 → 模态的对照。

import { FileText, ListChecks, SquareTerminal, Workflow, type LucideIcon } from "lucide-react";
import type { Artifact } from "@/lib/api";

/** 产物会落在的模态（chat / voice 没有产物），顺序即展示顺序 */
export const WORKSPACE_MODALITIES = ["animation", "game", "codelab", "material"] as const;
export type WorkspaceModality = (typeof WORKSPACE_MODALITIES)[number];

export const MODALITY_META: Record<WorkspaceModality, { label: string; icon: LucideIcon; verb: string }> = {
  animation: { label: "算法演示", icon: Workflow, verb: "做演示" },
  game: { label: "练习", icon: ListChecks, verb: "出练习" },
  codelab: { label: "编程", icon: SquareTerminal, verb: "写代码" },
  material: { label: "讲义与习题", icon: FileText, verb: "出讲义" },
};

/** 模态的短标签：包括 voice 等非工作区模态 */
export const MODALITY_LABEL: Record<string, string> = {
  animation: "算法演示",
  game: "练习",
  codelab: "编程",
  material: "讲义与习题",
  voice: "语音",
};

/** 后端生成器名 → 模态（对应 backend/app/agent/generators/*.py 的 name / modality） */
const GENERATOR_MODALITY: Record<string, WorkspaceModality> = {
  create_animation: "animation",
  create_algo_demo: "animation",
  create_stage_demo: "animation",
  create_quiz: "game",
  create_codelab: "codelab",
  create_material: "material",
};

export function modalityOf(a: Artifact): WorkspaceModality {
  const m = a.meta?.modality;
  if (typeof m === "string" && (WORKSPACE_MODALITIES as readonly string[]).includes(m)) return m as WorkspaceModality;
  const g = a.meta?.generator;
  if (g && GENERATOR_MODALITY[g]) return GENERATOR_MODALITY[g];
  if (a.kind === "material") return "material";
  return "animation";
}

/** 课程包开放的工作区模态，按固定顺序 */
export function workspaceModalities(modalities: string[] | undefined): WorkspaceModality[] {
  return WORKSPACE_MODALITIES.filter((m) => modalities?.includes(m));
}
