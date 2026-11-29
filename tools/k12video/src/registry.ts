// 视频登记表（Root.tsx 按它注册 Composition）
import type React from "react";
import { SortingP2, TOTAL as T1 } from "./sorting-p2/Video";
import { WhatIsAiP1, TOTAL as T2 } from "./what-is-ai-p1/Video";
import { PixelsP1, TOTAL as T3 } from "./pixels-p1/Video";
import { SearchingP2, TOTAL as T4 } from "./searching-p2/Video";
import { ClassifyP3, TOTAL as T5 } from "./classify-p3/Video";
import { DecisionTreeP3, TOTAL as T6 } from "./decision-tree-p3/Video";
import { NeuronP4, TOTAL as T7 } from "./neuron-p4/Video";
import { LlmP4, TOTAL as T8 } from "./llm-p4/Video";

export const REGISTRY: { id: string; component: React.FC; total: number }[] = [
  { id: "what-is-ai-p1", component: WhatIsAiP1, total: T2 },
  { id: "pixels-p1", component: PixelsP1, total: T3 },
  { id: "sorting-p2", component: SortingP2, total: T1 },
  { id: "searching-p2", component: SearchingP2, total: T4 },
  { id: "classify-p3", component: ClassifyP3, total: T5 },
  { id: "decision-tree-p3", component: DecisionTreeP3, total: T6 },
  { id: "neuron-p4", component: NeuronP4, total: T7 },
  { id: "llm-p4", component: LlmP4, total: T8 },
];
