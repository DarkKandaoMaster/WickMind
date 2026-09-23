"use client";

// 工作区 = 桌上一张纸（v2）：--desk 桌面底，纸面居中最大宽 760、圆角 6、纸面阴影。
// 纸面顶部：衬线弱色模态名 + 衬线粗体产物名 + 右侧等宽计数（iframe 发 WIDGET_PROGRESS {text} 更新，收不到就不显示），
// 下面一条细线；再下面是产物本身（html 类 = sandbox iframe，material 类 = 原生组件）。
// 没有选项卡、没有"新窗口打开"；同一会话多个产物时，纸下方一行"‹ 本节上一个：动画 · xxx"切换。

import { useEffect, useRef } from "react";
import { ChevronLeft, ChevronRight, Download, FileText, Presentation } from "lucide-react";
import type { Artifact, LessonStepDef, MaterialData, WidgetEvent } from "@/lib/api";
import type { WaitingStatus } from "@/store/chat";
import { MODALITY_META, modalityOf, type WorkspaceModality } from "@/lib/theme";
import { EXPANDED_THRESHOLD } from "@/lib/waiting";
import { Mascot } from "@/components/mascot";
import { cn } from "@/lib/utils";

interface Props {
  artifacts: Artifact[];
  activeId: string | null;
  theme?: string | null;
  /** 生成中的等待态：预计 ≥ 20 s 或有阶段信息时纸面上画骨架 */
  status?: WaitingStatus | null;
  /** 上课会话：切换行写"本节上一个"，空纸面列出本节步骤 */
  lessonSteps?: (LessonStepDef & { state?: string })[] | null;
  /** 纸面右上角计数（按产物 id） */
  progress: Record<string, string>;
  onSelect: (id: string) => void;
  onProgress: (artifactId: string, text: string) => void;
  /** 产物里的运行器（练习 / 代码 / 绘本）上报事件时回调；用于写学习记录 */
  onWidgetEvent?: (artifact: Artifact, ev: WidgetEvent) => void;
}

/** 生成器正在做的东西要不要在纸面上画骨架 */
export function showsSkeleton(status?: WaitingStatus | null): boolean {
  const pending = status && !status.done && !status.failed ? status : null;
  return !!pending && (pending.stages.length > 0 || (pending.expected !== null && pending.expected >= EXPANDED_THRESHOLD));
}

export function WorkspacePanel({ artifacts, activeId, theme, status, lessonSteps, progress, onSelect, onProgress, onWidgetEvent }: Props) {
  const active = artifacts.find((a) => a.id === activeId) ?? artifacts.at(-1) ?? null;
  const iframeRef = useRef<HTMLIFrameElement>(null);
  const skeleton = showsSkeleton(status);

  // sandbox iframe 的 origin 是 "null"，只认来自当前 iframe 窗口的消息
  useEffect(() => {
    const handler = (e: MessageEvent) => {
      const data = e.data as { type?: string; text?: unknown } | null;
      if (!data || !active || e.source !== iframeRef.current?.contentWindow) return;
      if (data.type === "WIDGET_EVENT") onWidgetEvent?.(active, data as WidgetEvent);
      else if (data.type === "WIDGET_PROGRESS" && typeof data.text === "string") onProgress(active.id, data.text);
    };
    window.addEventListener("message", handler);
    return () => window.removeEventListener("message", handler);
  }, [active, onWidgetEvent, onProgress]);

  const idx = active ? artifacts.findIndex((a) => a.id === active.id) : -1;
  const prev = idx > 0 ? artifacts[idx - 1] : null;
  const next = idx >= 0 && idx < artifacts.length - 1 ? artifacts[idx + 1] : null;
  const scope = lessonSteps ? "本节" : "";

  return (
    <section aria-label="工作区" className="flex h-full min-w-0 flex-1 flex-col items-center gap-3.5 bg-desk px-8 pb-5 pt-7">
      <div className="flex min-h-0 w-full max-w-[760px] flex-1 flex-col overflow-hidden rounded-[6px] bg-card shadow-paper">
        {skeleton ? (
          <Skeleton status={status!} theme={theme} />
        ) : active ? (
          <>
            <PaperHeader
              modality={MODALITY_META[modalityOf(active)].label}
              title={active.title}
              counter={progress[active.id] ?? materialCounter(active)}
            />
            <ArtifactView artifact={active} iframeRef={iframeRef} />
          </>
        ) : (
          <EmptyPaper theme={theme} steps={lessonSteps} />
        )}
      </div>

      {!skeleton && (prev || next) && (
        <div className="flex w-full max-w-[760px] items-center gap-4 px-1 text-[13.5px] text-foreground-2">
          {prev && <SwitchLink artifact={prev} label={`${scope}上一个：`} dir="prev" onSelect={onSelect} />}
          <span className="flex-1" />
          {next && <SwitchLink artifact={next} label={`${scope}下一个：`} dir="next" onSelect={onSelect} />}
        </div>
      )}
    </section>
  );
}

function PaperHeader({ modality, title, counter }: { modality: string; title: string; counter?: string | null }) {
  return (
    <div className="mx-11 mt-9 flex shrink-0 items-baseline gap-3 border-b border-border-soft pb-4">
      <span className="shrink-0 font-serif text-[15px] text-muted-foreground">{modality}</span>
      <span className="min-w-0 flex-1 truncate font-serif text-[22px] font-bold">{title}</span>
      {counter && <span className="shrink-0 font-mono text-[13px] text-muted-foreground">{counter}</span>}
    </div>
  );
}

function SwitchLink({
  artifact,
  label,
  dir,
  onSelect,
}: {
  artifact: Artifact;
  label: string;
  dir: "prev" | "next";
  onSelect: (id: string) => void;
}) {
  const meta = MODALITY_META[modalityOf(artifact)];
  const Icon = meta.icon;
  return (
    <button
      type="button"
      onClick={() => onSelect(artifact.id)}
      className="flex min-w-0 items-center gap-2 rounded-md px-1 py-0.5 transition-colors hover:text-foreground"
    >
      {dir === "prev" && <ChevronLeft className="size-4 shrink-0" aria-hidden />}
      <span className="shrink-0 text-muted-foreground">{label}</span>
      <Icon className="size-4 shrink-0" aria-hidden />
      <span className="min-w-0 truncate">
        {meta.label} · {artifact.title}
      </span>
      {dir === "next" && <ChevronRight className="size-4 shrink-0" aria-hidden />}
    </button>
  );
}

function materialCounter(a: Artifact): string | null {
  if (a.kind !== "material") return null;
  const d = a.data as MaterialData | undefined;
  return d?.pages ? `${d.format_name ?? ""} · ${d.pages} 页`.replace(/^ · /, "") : null;
}

/** 还没有产物的纸面（上课会话）：小灯 + 一句说明 + 本节步骤 */
function EmptyPaper({ theme, steps }: { theme?: string | null; steps?: (LessonStepDef & { state?: string })[] | null }) {
  const visual = (steps ?? []).filter((s) => s.kind !== "explain" && s.kind !== "summary" && s.state !== "done");
  const explaining = (steps ?? []).find((s) => s.state === "current")?.kind === "explain";
  return (
    <div className="flex flex-1 flex-col items-center justify-center gap-4 px-11 py-9 text-center">
      <Mascot theme={theme} size={56} halo />
      <p className="font-serif text-[20px] font-semibold">这张纸先空着</p>
      <p className="max-w-[360px] text-[14px] leading-[1.7] text-muted-foreground">
        {visual.length > 0
          ? `这一节的${visual.map((s) => s.label).join("、")}会出现在这里。${explaining ? "先在左边听小灯讲一讲。" : "跟小灯说一声就开始。"}`
          : "小灯做的动画、练习、绘本会出现在这里。"}
      </p>
    </div>
  );
}

/** 生成中的纸面骨架：shimmer 1.6 s，与头像脉动同步 */
function Skeleton({ status, theme }: { status: WaitingStatus; theme?: string | null }) {
  const stage = status.stageIndex >= 0 ? status.stages[status.stageIndex] : null;
  const isStory = status.modality === "storybook";
  const label = MODALITY_META[status.modality as WorkspaceModality]?.label;
  return (
    <div className="flex flex-1 flex-col gap-5 px-11 py-9">
      <div className="flex items-baseline gap-3 border-b border-border-soft pb-4">
        {label && <span className="font-serif text-[15px] text-muted-foreground">{label}</span>}
        <span className="h-6 w-1/3 rounded-md shimmer" />
      </div>
      <div className="relative flex flex-1 items-center justify-center rounded-md border border-dashed">
        <div className="absolute inset-6 flex items-end justify-center gap-6 opacity-40" aria-hidden>
          {[40, 70, 55, 30, 60].map((h, i) => (
            <div key={i} className="w-12 rounded-t-md shimmer" style={{ height: `${h}%` }} />
          ))}
        </div>
        <div className="relative flex flex-col items-center">
          <span className="flex size-14 items-center justify-center rounded-full bg-card glow-ring-pulse">
            <Mascot theme={theme} size={40} />
          </span>
          <p className="mt-3 font-serif text-[16px] font-semibold">
            {stage ? `小灯正在${stage}` : status.text.replace(/[…\.]+$/u, "")}
            {status.detail && <span className="ml-1 font-mono text-[13px] font-normal text-foreground-2">{status.detail}</span>}
            ……
          </p>
          <p className="mt-1 text-[13px] text-muted-foreground">{isStory ? "每页画好就能先翻着看" : "会一次做完，不会半途出现"}</p>
        </div>
      </div>
      <div className="flex gap-2">
        <div className="h-10 flex-1 rounded-xl shimmer" />
        <div className="h-10 w-28 rounded-xl shimmer" />
      </div>
    </div>
  );
}

function ArtifactView({ artifact, iframeRef }: { artifact: Artifact; iframeRef: React.RefObject<HTMLIFrameElement | null> }) {
  if (artifact.kind === "html" && artifact.html) {
    return (
      // 纸面内边距：iframe 外留 32px，加上运行器自己的小边距 ≈ 设计稿纸面的 44px
      <div className="flex min-h-0 flex-1 flex-col px-8 pb-6 pt-4">
        <iframe
          ref={iframeRef}
          key={artifact.id}
          title={artifact.title}
          srcDoc={artifact.html}
          sandbox="allow-scripts allow-forms allow-modals allow-popups"
          className="min-h-0 w-full flex-1 border-0 bg-transparent"
        />
      </div>
    );
  }
  if (artifact.kind === "material" && artifact.data) {
    return <MaterialView data={artifact.data as MaterialData} />;
  }
  return <div className="px-11 py-6 text-sm text-muted-foreground">该类型（{artifact.kind}）的渲染器尚未接入。</div>;
}

function formatSize(bytes?: number) {
  if (!bytes) return null;
  return bytes >= 1024 * 1024 ? `${(bytes / 1024 / 1024).toFixed(1)} MB` : `${Math.round(bytes / 1024)} KB`;
}

/** 教学资料：文件行（图标 / 文件名 / 页数 大小 副标题 / 墨色下载）+ 每节一段大纲（序号 / 衬线标题 / 要点 / 讲者备注） */
function MaterialView({ data }: { data: MaterialData }) {
  const Icon = data.format === "pptx" ? Presentation : FileText;
  const sub = [data.pages && `${data.pages} 页`, formatSize(data.size_bytes), data.subtitle].filter(Boolean).join(" · ");
  return (
    <div className="flex min-h-0 flex-1 flex-col gap-4 overflow-y-auto px-11 pb-9 pt-5">
      <div className="flex items-center gap-3.5 rounded-xl border bg-background p-4">
        <span className="flex size-11 shrink-0 items-center justify-center rounded-lg bg-primary-soft text-primary-deep">
          <Icon className="size-5" aria-hidden />
        </span>
        <div className="min-w-0 flex-1">
          <div className="truncate text-[15px] font-semibold">{data.filename}</div>
          {sub && <div className="truncate text-[12.5px] text-muted-foreground">{sub}</div>}
        </div>
        <a
          href={data.url}
          download={data.filename}
          className={cn("ink-button inline-flex h-10 shrink-0 items-center gap-1.5 rounded-xl px-4 text-[14px] font-semibold transition-opacity hover:opacity-90")}
        >
          <Download className="size-4" aria-hidden />
          下载 {data.format_name}
        </a>
      </div>
      <ol className="flex flex-col">
        {data.sections.map((sec, i) => (
          <li key={i} className="border-b border-border-soft py-4 last:border-b-0">
            <div className="flex items-baseline gap-3 font-serif text-[17px] font-semibold">
              <span className="font-mono text-[13px] font-normal text-muted-foreground">{String(i + 1).padStart(2, "0")}</span>
              {sec.heading}
            </div>
            <ul className="mt-2 list-disc space-y-1 pl-12 text-[14.5px] leading-[1.7] text-foreground-2">
              {sec.bullets.map((b, j) => (
                <li key={j}>{b}</li>
              ))}
            </ul>
            {sec.notes && (
              <p className="ml-8 mt-2.5 rounded-lg bg-muted px-3 py-2 text-[12.5px] leading-5 text-foreground-2">讲者备注 · {sec.notes}</p>
            )}
          </li>
        ))}
      </ol>
    </div>
  );
}
