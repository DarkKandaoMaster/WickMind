// 课程包只有一个 profile；前端只认 profile.modalities（主色在 globals.css 的 :root，全站一套）。
// 这里放模态的展示名、示例句，以及产物 → 模态的对照。

import { FileText, ListChecks, SquareTerminal, Workflow, type LucideIcon } from "lucide-react";
import type { Artifact } from "@/lib/api";

/** 工作区里有面板的模态（chat / voice 不在工作区出现），顺序即展示顺序 */
export const WORKSPACE_MODALITIES = ["animation", "game", "codelab", "material"] as const;
export type WorkspaceModality = (typeof WORKSPACE_MODALITIES)[number];

export const MODALITY_META: Record<
  WorkspaceModality,
  { label: string; icon: LucideIcon; verb: string; examples: string[] }
> = {
  animation: {
    label: "算法演示",
    icon: Workflow,
    verb: "做演示",
    examples: ["演示一下哈夫曼树怎么构造", "一步步演示二叉树的中序遍历"],
  },
  game: { label: "练习", icon: ListChecks, verb: "出练习", examples: ["出几道二叉树遍历的练习题", "考考我完全二叉树的性质"] },
  codelab: { label: "编程", icon: SquareTerminal, verb: "写代码", examples: ["给我一道求二叉树深度的编程题", "给我一道统计叶子结点个数的编程题"] },
  material: { label: "讲义与习题", icon: FileText, verb: "出讲义", examples: ["出一份二叉树遍历的讲义", "出一套哈夫曼树的课后习题（含答案）"] },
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
  create_quiz: "game",
  create_codelab: "codelab",
  create_material: "material",
};

export function modalityOf(a: Artifact): WorkspaceModality {
  const g = a.meta?.generator;
  if (g && GENERATOR_MODALITY[g]) return GENERATOR_MODALITY[g];
  if (a.kind === "material") return "material";
  return "animation";
}

/** 课程包开放的工作区模态，按固定顺序 */
export function workspaceModalities(modalities: string[] | undefined): WorkspaceModality[] {
  return WORKSPACE_MODALITIES.filter((m) => modalities?.includes(m));
}

/** 首页固定 4 条示例（点了直接新建自由会话发出去） */
export const CHAT_EXAMPLES = [
  "中序遍历和后序遍历有什么区别？",
  "演示一下哈夫曼树怎么构造",
  "给我一道求二叉树深度的编程题",
  "完全二叉树的性质 4 怎么证明？",
];

/** 示例句前的小图标：命中某个模态的示例就用该模态图标，否则为 null（调用方用问答图标） */
export function exampleIcon(text: string, modalities: string[] | undefined): LucideIcon | null {
  for (const m of workspaceModalities(modalities)) if (MODALITY_META[m].examples.includes(text)) return MODALITY_META[m].icon;
  return null;
}
