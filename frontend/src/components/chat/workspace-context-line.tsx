"use client";

// 输入框上方一行小字："正在看：《标题》 · 第 3 题 / 6，本题还没作答"。
// 这是学生和小灯对"这个 / 这道题 / 我的代码"指代的共识：这句话发出去时，右边这张纸的内容与状态会一起带给小灯。
// 样式克制：12.5 px、弱色、单行截断，不加边框卡片。

import type { Artifact, WorkspaceState } from "@/lib/api";
import { MODALITY_META, modalityOf } from "@/lib/theme";

export function WorkspaceContextLine({ artifact, state }: { artifact: Artifact; state?: WorkspaceState | null }) {
  const meta = MODALITY_META[modalityOf(artifact)];
  const Icon = meta.icon;
  const text = `正在看：《${artifact.title}》${state?.summary ? ` · ${state.summary}` : ""}`;
  return (
    <div
      className="hidden shrink-0 items-center gap-1.5 px-[28px] pb-1.5 text-[12.5px] leading-5 text-muted-foreground md:flex"
      title={`${meta.label} · ${text.slice(4)}\n发消息时小灯能看到这张纸和你的作答情况`}
      data-testid="workspace-context"
    >
      <Icon className="size-3.5 shrink-0" aria-hidden />
      <span className="min-w-0 truncate">{text}</span>
    </div>
  );
}
