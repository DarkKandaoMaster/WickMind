"use client";

import { useEffect, useRef } from "react";
import { Download, ExternalLink, FileText, Presentation } from "lucide-react";
import { cn } from "@/lib/utils";
import type { Artifact, MaterialData, WidgetEvent } from "@/lib/api";
import type { WaitingStatus } from "@/store/chat";
import { MODALITY_META, modalityOf, workspaceModalities, type WorkspaceModality } from "@/lib/theme";
import { EXPANDED_THRESHOLD } from "@/lib/waiting";
import { Mascot } from "@/components/mascot";

interface Props {
  artifacts: Artifact[];
  activeId: string | null;
  /** profile.modalities：只列该学段开放的模态 */
  modalities?: string[];
  theme?: string | null;
  /** 生成中的等待态：预计 ≥ 20 s 时在工作区显示骨架 */
  status?: WaitingStatus | null;
  onSelect: (id: string) => void;
  /** 空态示例胶囊：点击 = 发送该句 */
  onExample?: (text: string) => void;
  /** 产物里的运行器（练习 / 代码）上报事件时回调；用于写学习记录 */
  onWidgetEvent?: (artifact: Artifact, ev: WidgetEvent) => void;
}

/**
 * 右侧工作区：标签页按 artifact 的模态分组（动画 / 练习 / 编程 / 绘本 / 资料），
 * html 类产物用 sandbox iframe 渲染，material 类用原生组件。
 */
export function WorkspacePanel({ artifacts, activeId, modalities, theme, status, onSelect, onExample, onWidgetEvent }: Props) {
  const active = artifacts.find((a) => a.id === activeId) ?? null;
  const iframeRef = useRef<HTMLIFrameElement>(null);
  const tabs = workspaceModalities(modalities);
  const activeModality = active ? modalityOf(active) : null;
  const pending = status && !status.done && !status.failed ? status : null;
  const pendingModality = pending?.modality as WorkspaceModality | undefined;
  const showSkeleton = !!pending && (pending.stages.length > 0 || (pending.expected !== null && pending.expected >= EXPANDED_THRESHOLD));

  // sandbox iframe 的 origin 是 "null"，只认来自当前 iframe 窗口的消息
  useEffect(() => {
    const handler = (e: MessageEvent) => {
      const data = e.data as Partial<WidgetEvent> | null;
      if (!data || data.type !== "WIDGET_EVENT" || !active) return;
      if (e.source !== iframeRef.current?.contentWindow) return;
      onWidgetEvent?.(active, data as WidgetEvent);
    };
    window.addEventListener("message", handler);
    return () => window.removeEventListener("message", handler);
  }, [active, onWidgetEvent]);

  const byModality = (m: WorkspaceModality) => artifacts.filter((a) => modalityOf(a) === m);

  return (
    <div className="flex h-full flex-col bg-card">
      <div className="flex h-[46px] shrink-0 items-center gap-1 overflow-x-auto border-b px-3">
        {tabs.map((m) => {
          const meta = MODALITY_META[m];
          const Icon = meta.icon;
          const items = byModality(m);
          const on = activeModality === m && !showSkeleton;
          const busy = pendingModality === m;
          return (
            <button
              key={m}
              onClick={() => items.length && onSelect(items.at(-1)!.id)}
              disabled={items.length === 0}
              className={cn(
                "relative inline-flex h-[34px] shrink-0 items-center gap-1.5 rounded-[calc(var(--radius)*0.6)] px-3 text-[13.5px] text-muted-foreground transition-colors",
                items.length > 0 && !on && "hover:bg-muted hover:text-foreground",
                (on || busy) && "bg-glow-soft font-semibold text-foreground",
                (on || busy) &&
                  "after:absolute after:inset-x-3 after:-bottom-px after:h-0.5 after:rounded after:bg-glow-deep after:shadow-[0_0_8px_var(--glow)]",
                items.length === 0 && !busy && "opacity-45",
              )}
            >
              <Icon className="size-4" aria-hidden />
              {meta.label}
              {busy ? (
                <span className="glow-dots ml-0.5">
                  <span />
                  <span />
                  <span />
                </span>
              ) : (
                items.length > 1 && (
                  <span className="inline-flex h-4 min-w-4 items-center justify-center rounded-full bg-primary px-1 text-[10.5px] font-semibold text-primary-foreground">
                    {items.length}
                  </span>
                )
              )}
            </button>
          );
        })}
        <span className="flex-1" />
        {active?.kind === "html" && active.html && !showSkeleton ? (
          <button
            onClick={() => openInWindow(active)}
            aria-label="新窗口打开"
            title="新窗口打开"
            className="inline-flex size-[30px] shrink-0 items-center justify-center rounded-[calc(var(--radius)*0.6)] text-muted-foreground hover:bg-muted hover:text-foreground"
          >
            <ExternalLink className="size-4" />
          </button>
        ) : (
          <span className="shrink-0 text-[12px] text-muted-foreground">工作区</span>
        )}
      </div>

      {showSkeleton ? (
        <Skeleton status={pending!} theme={theme} />
      ) : active ? (
        <>
          {activeModality && byModality(activeModality).length > 1 && (
            <div className="flex shrink-0 flex-wrap gap-1.5 border-b bg-background px-3 py-2">
              {byModality(activeModality).map((a, i) => (
                <button
                  key={a.id}
                  onClick={() => onSelect(a.id)}
                  className={cn(
                    "max-w-[240px] truncate rounded-full border px-2.5 py-0.5 text-[12.5px] transition-colors",
                    a.id === activeId ? "border-primary bg-primary-soft text-primary-deep" : "bg-muted text-foreground-2 hover:text-foreground",
                  )}
                >
                  {i + 1}. {a.title}
                </button>
              ))}
            </div>
          )}
          <ArtifactView artifact={active} iframeRef={iframeRef} />
        </>
      ) : (
        <EmptyState theme={theme} modalities={tabs} onExample={onExample} />
      )}
    </div>
  );
}

/** 空态：吉祥物 56 + "这里是工作区" + 一句引导 + 按学段模态给的示例胶囊（点击 = 发送该句） */
function EmptyState({
  theme,
  modalities,
  onExample,
}: {
  theme?: string | null;
  modalities: WorkspaceModality[];
  onExample?: (text: string) => void;
}) {
  const verbs = modalities.map((m) => MODALITY_META[m].verb);
  const examples = modalities.slice(0, 3).map((m) => MODALITY_META[m].examples[0]);
  return (
    <div className="flex flex-1 items-center justify-center p-8">
      <div className="flex max-w-[420px] flex-col items-center rounded-[var(--radius)] border border-dashed px-8 py-10 text-center">
        <Mascot theme={theme} size={56} halo />
        <p className="mt-4 text-[15px] font-semibold">这里是工作区</p>
        <p className="mt-1.5 text-[13.5px] leading-6 text-muted-foreground">
          当我为你{verbs.length ? verbs.join("、") : "做动画、练习"}时，会出现在这里。
          {examples.length > 0 && (
            <>
              <br />
              试试对我说：
            </>
          )}
        </p>
        {examples.length > 0 && (
          <div className="mt-4 flex flex-wrap justify-center gap-2">
            {examples.map((t) => (
              <button
                key={t}
                onClick={() => onExample?.(t)}
                className="rounded-full border bg-muted px-3 py-1 text-[12.5px] text-foreground transition-colors hover:border-primary hover:bg-primary-soft hover:text-primary-deep"
              >
                {t}
              </button>
            ))}
          </div>
        )}
      </div>
    </div>
  );
}

/** 生成中的工作区骨架：shimmer 1.6 s，与头像脉动同步 */
function Skeleton({ status, theme }: { status: WaitingStatus; theme?: string | null }) {
  const stage = status.stageIndex >= 0 ? status.stages[status.stageIndex] : null;
  const isStory = status.modality === "storybook";
  return (
    <div className="flex flex-1 flex-col gap-4 p-5">
      <div className="h-6 w-1/2 rounded-md shimmer" />
      <div className="relative flex flex-1 items-center justify-center rounded-[var(--radius)] border border-dashed">
        <div className="absolute inset-4 flex items-end justify-center gap-6 opacity-50" aria-hidden>
          {[40, 70, 55, 30, 60].map((h, i) => (
            <div key={i} className="w-12 rounded-t-md shimmer" style={{ height: `${h}%` }} />
          ))}
        </div>
        <div className="relative flex flex-col items-center">
          <span className="flex size-14 items-center justify-center rounded-full bg-card glow-ring-pulse">
            <Mascot theme={theme} size={40} />
          </span>
          <p className="mt-3 text-[15px] font-semibold">
            {stage ? `小灯正在${stage}` : status.text.replace(/[…\.]+$/u, "")}
            {status.detail && <span className="ml-1 font-mono text-[13px] font-normal text-foreground-2">{status.detail}</span>}
            ……
          </p>
          <p className="mt-1 text-[13px] text-muted-foreground">{isStory ? "每页画好就能先翻着看" : "会一次做完，不会半途出现"}</p>
        </div>
      </div>
      <div className="h-12 rounded-[calc(var(--radius)*0.8)] shimmer" />
      <div className="flex gap-2">
        <div className="h-8 w-20 rounded-[calc(var(--radius)*0.8)] shimmer" />
        <div className="h-8 w-20 rounded-[calc(var(--radius)*0.8)] shimmer" />
        <div className="h-8 w-20 rounded-[calc(var(--radius)*0.8)] shimmer" />
      </div>
    </div>
  );
}

function openInWindow(artifact: Artifact) {
  const w = window.open("", "_blank");
  if (!w || !artifact.html) return;
  w.document.open();
  w.document.write(artifact.html);
  w.document.close();
}

function ArtifactView({ artifact, iframeRef }: { artifact: Artifact; iframeRef: React.RefObject<HTMLIFrameElement | null> }) {
  if (artifact.kind === "html" && artifact.html) {
    // 练习 / 编程 / 绘本的固定模板自带标题栏；只有模型直接写的动画没有，这里补一行
    const showTitle = modalityOf(artifact) === "animation";
    return (
      <div className="flex min-h-0 flex-1 flex-col">
        {showTitle && (
          <h2 className="shrink-0 truncate px-5 pb-2 pt-3.5 text-[calc(var(--fs-base)+2px)] font-semibold">{artifact.title}</h2>
        )}
        <iframe
          ref={iframeRef}
          key={artifact.id}
          title={artifact.title}
          srcDoc={artifact.html}
          sandbox="allow-scripts allow-forms allow-modals allow-popups"
          className="min-h-0 flex-1 border-0 bg-white"
        />
      </div>
    );
  }
  if (artifact.kind === "material" && artifact.data) {
    return <MaterialView data={artifact.data as MaterialData} />;
  }
  return <div className="p-6 text-sm text-muted-foreground">该类型（{artifact.kind}）的渲染器尚未接入。</div>;
}

function formatSize(bytes?: number) {
  if (!bytes) return null;
  return bytes >= 1024 * 1024 ? `${(bytes / 1024 / 1024).toFixed(1)} MB` : `${Math.round(bytes / 1024)} KB`;
}

/** 教学资料：文件行（图标 soft 底 / 文件名 / 页数 大小 副标题 / 下载）+ 每节一张大纲卡（序号 / 标题 / 要点 / 讲者备注） */
function MaterialView({ data }: { data: MaterialData }) {
  const Icon = data.format === "pptx" ? Presentation : FileText;
  const sub = [data.pages && `${data.pages} 页`, formatSize(data.size_bytes), data.subtitle].filter(Boolean).join(" · ");
  return (
    <div className="flex min-h-0 flex-1 flex-col gap-3 overflow-y-auto p-5">
      <div className="flex items-center gap-3.5 rounded-[var(--radius)] border bg-card p-4 shadow-card">
        <span className="flex size-11 shrink-0 items-center justify-center rounded-[calc(var(--radius)*0.6)] bg-primary-soft text-primary">
          <Icon className="size-5" aria-hidden />
        </span>
        <div className="min-w-0 flex-1">
          <div className="truncate text-[15px] font-semibold">{data.filename}</div>
          {sub && <div className="truncate text-[12.5px] text-muted-foreground">{sub}</div>}
        </div>
        <a
          href={data.url}
          download={data.filename}
          className="inline-flex h-9 shrink-0 items-center gap-1.5 rounded-[calc(var(--radius)*0.8)] bg-primary px-3.5 text-[14px] font-medium text-primary-foreground transition-opacity hover:opacity-90"
        >
          <Download className="size-4" aria-hidden />
          下载 {data.format_name}
        </a>
      </div>
      <ol className="flex flex-col gap-3">
        {data.sections.map((sec, i) => (
          <li key={i} className="rounded-[var(--radius)] border bg-card p-4">
            <div className="flex items-center gap-2.5 text-[15px] font-semibold">
              <span className="flex size-6 shrink-0 items-center justify-center rounded-[6px] bg-primary-soft font-mono text-[12px] text-primary-deep">
                {i + 1}
              </span>
              {sec.heading}
            </div>
            <ul className="mt-2 list-disc space-y-1 pl-9 text-[14px] leading-6 text-foreground-2">
              {sec.bullets.map((b, j) => (
                <li key={j}>{b}</li>
              ))}
            </ul>
            {sec.notes && (
              <p className="mt-2.5 rounded-[calc(var(--radius)*0.5)] bg-muted px-3 py-2 text-[12.5px] leading-5 text-foreground-2">
                讲者备注 · {sec.notes}
              </p>
            )}
          </li>
        ))}
      </ol>
    </div>
  );
}
