// 学段只是 pack.yaml 里的 profile，前端只认 profile.theme（主色三件套在 globals.css 的 [data-theme=...]）
// 和 profile.modalities。这里放模态的展示名、示例句，以及产物 → 模态的对照。

import { BookOpen, Clapperboard, Code2, FileText, Gamepad2, type LucideIcon } from "lucide-react";
import type { Artifact } from "@/lib/api";

/** 工作区里有面板的模态（chat / voice 不在工作区出现），顺序即标签页顺序 */
export const WORKSPACE_MODALITIES = ["animation", "game", "codelab", "storybook", "material"] as const;
export type WorkspaceModality = (typeof WORKSPACE_MODALITIES)[number];

export const MODALITY_META: Record<
  WorkspaceModality,
  { label: string; icon: LucideIcon; verb: string; examples: string[] }
> = {
  animation: {
    label: "动画",
    icon: Clapperboard,
    verb: "做动画",
    examples: ["用动画演示机器是怎么从例子里学会分类的", "看看一张图片是怎么变成一堆数字的"],
  },
  game: { label: "练习", icon: Gamepad2, verb: "出练习", examples: ["考考我：AI 能做什么、不能做什么", "出几道关于身边人工智能的小题目"] },
  codelab: { label: "编程", icon: Code2, verb: "写代码", examples: ["写段 Python 让电脑按几个问题判断动物是什么", "给我一道用代码算神经元加权求和的题"] },
  storybook: { label: "绘本", icon: BookOpen, verb: "讲故事", examples: ["讲一个机器人学认水果的故事", "用绘本讲讲家里的 AI 是怎么听懂我说话的"] },
  material: { label: "资料", icon: FileText, verb: "整理资料", examples: ["把神经网络是怎么工作的整理成 PPT", "整理一份关于 AI 偏见与公平的 Word 讲义"] },
};

/** 首页学段卡上的小胶囊：包括 voice 等非工作区模态 */
export const MODALITY_LABEL: Record<string, string> = {
  animation: "动画",
  game: "练习",
  codelab: "编程",
  storybook: "绘本",
  material: "资料",
  voice: "语音",
};

/** 后端生成器名 → 模态（对应 backend/app/agent/generators/*.py 的 name / modality） */
const GENERATOR_MODALITY: Record<string, WorkspaceModality> = {
  create_animation: "animation",
  create_quiz: "game",
  create_codelab: "codelab",
  create_storybook: "storybook",
  create_material: "material",
};

export function modalityOf(a: Artifact): WorkspaceModality {
  const g = a.meta?.generator;
  if (g && GENERATOR_MODALITY[g]) return GENERATOR_MODALITY[g];
  if (a.kind === "material") return "material";
  return "animation";
}

/** 该学段开放的工作区模态，按固定顺序 */
export function workspaceModalities(modalities: string[] | undefined): WorkspaceModality[] {
  return WORKSPACE_MODALITIES.filter((m) => modalities?.includes(m));
}

/** 首页"固定 4 条示例"里补位用的普通问答示例 */
export const CHAT_EXAMPLES = ["用一个身边的例子讲讲什么是人工智能", "为什么 AI 有时候会一本正经地胡说？", "人工智能和普通的电脑程序有什么不一样？"];
