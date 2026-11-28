// 颜色全站一套（globals.css 的方格纸 token）；这里放模态的展示名、图标，以及产物 → 模态的对照。
// 节页分段标签、问小灯里的产物引用、产物面板头都直接用 MODALITY_META。

import { BookOpen, FileText, ListChecks, Puzzle, SquareTerminal, Workflow, type LucideIcon } from "lucide-react";
import type { Artifact } from "@/lib/api";

/** 产物会落在的模态（chat / voice 没有产物），顺序即展示顺序 */
export const WORKSPACE_MODALITIES = ["animation", "storybook", "game", "play", "codelab", "material"] as const;
export type WorkspaceModality = (typeof WORKSPACE_MODALITIES)[number];

export const MODALITY_META: Record<WorkspaceModality, { label: string; icon: LucideIcon; verb: string }> = {
  animation: { label: "演示", icon: Workflow, verb: "做演示" },
  storybook: { label: "绘本", icon: BookOpen, verb: "讲绘本" },
  game: { label: "练习", icon: ListChecks, verb: "出练习" },
  // 游戏版小游戏（"玩一玩"，POST /api/lesson/activity 出的产物 meta.modality = "play"）
  play: { label: "小游戏", icon: Puzzle, verb: "玩小游戏" },
  codelab: { label: "编程", icon: SquareTerminal, verb: "写代码" },
  material: { label: "讲义与习题", icon: FileText, verb: "出讲义" },
};

/** 后端生成器名 → 模态（对应 backend/app/agent/generators/*.py 的 name / modality） */
const GENERATOR_MODALITY: Record<string, WorkspaceModality> = {
  create_animation: "animation",
  create_algo_demo: "animation",
  create_stage_demo: "animation",
  create_storybook: "storybook",
  create_quiz: "game",
  create_codelab: "codelab",
  create_material: "material",
};

export function isWorkspaceModality(m: unknown): m is WorkspaceModality {
  return typeof m === "string" && (WORKSPACE_MODALITIES as readonly string[]).includes(m);
}

export function modalityOf(a: Artifact): WorkspaceModality {
  const m = a.meta?.modality;
  if (isWorkspaceModality(m)) return m;
  const g = a.meta?.generator;
  if (g && GENERATOR_MODALITY[g]) return GENERATOR_MODALITY[g];
  if (a.kind === "material") return "material";
  return "animation";
}
