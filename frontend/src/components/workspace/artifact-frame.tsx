"use client";

// 产物渲染器（课堂版起取代"桌上一张纸"的 workspace-panel）：一个产物 = 一块白面板，
// 面板头 = 模态名（弱色）+ 产物名（粗）+ 右侧等宽计数（iframe 发 WIDGET_PROGRESS {text}），下面是产物本身：
//   html 类 = sandbox iframe（srcDoc，没有 allow-same-origin，origin 是 "null"）；material 类 = 文件行 + 大纲。
// iframe ↔ 父页面的 postMessage 约定与原来相同（只认当前 iframe 窗口发来的消息）：
//   WIDGET_EVENT → onWidgetEvent（写学习记录）；WIDGET_PROGRESS → 计数；WIDGET_STATE → onState（随下一句话带给小灯）；
//   CODE_RUN / CODE_SUBMIT → 父页面代发 /api/code/run|submit，再回 CODE_RESULT（code-bridge.ts），提交回包交给 onCodeSubmitted。
// 节页 / 做作业页 / 课堂模式页都可以直接用；ChatArtifactFrame 是接好 chat store 的版本。

import { useEffect, useRef, useState } from "react";
import { Download, FileText, Presentation } from "lucide-react";
import type { Artifact, JudgeResult, MaterialData, WidgetEvent, WorkspaceState } from "@/lib/api";
import { MODALITY_META, modalityOf } from "@/lib/theme";
import { useChat } from "@/store/chat";
import { handleCodeRequest, parseCodeRequest } from "./code-bridge";
import { cn } from "@/lib/utils";

/** 把 iframe 发来的 WIDGET_STATE 收拾成 {summary, detail}：只留字符串，限长，防止产物乱发把请求撑大 */
export function parseWidgetState(data: { summary?: unknown; detail?: unknown }): WorkspaceState | null {
  const state: WorkspaceState = {};
  if (typeof data.summary === "string" && data.summary.trim()) state.summary = data.summary.trim().slice(0, 120);
  if (data.detail && typeof data.detail === "object" && !Array.isArray(data.detail)) {
    const detail: Record<string, string> = {};
    for (const [k, v] of Object.entries(data.detail as Record<string, unknown>).slice(0, 20)) {
      if (v === null || v === undefined || typeof v === "object") continue;
      const s = String(v);
      if (s) detail[k.slice(0, 40)] = s.slice(0, 4000);
    }
    if (Object.keys(detail).length) state.detail = detail;
  }
  return state.summary || state.detail ? state : null;
}

export interface ArtifactFrameProps {
  artifact: Artifact;
  /** 编程题提交要用的会话 id（运行不需要） */
  sessionId?: string | null;
  /** iframe 高度（CSS 长度）；默认按模态给：演示 / 练习 560、编程 680 */
  height?: string;
  /** 不画面板头（外面自己写了标题） */
  headless?: boolean;
  className?: string;
  onWidgetEvent?: (artifact: Artifact, ev: WidgetEvent) => void;
  onProgress?: (artifactId: string, text: string) => void;
  onState?: (artifactId: string, state: WorkspaceState) => void;
  onCodeSubmitted?: (res: JudgeResult) => void;
}

export function ArtifactFrame({
  artifact,
  sessionId,
  height,
  headless,
  className,
  onWidgetEvent,
  onProgress,
  onState,
  onCodeSubmitted,
}: ArtifactFrameProps) {
  const iframeRef = useRef<HTMLIFrameElement>(null);
  const [counter, setCounter] = useState<string | null>(null);
  const sessionRef = useRef(sessionId);
  useEffect(() => {
    sessionRef.current = sessionId;
  }, [sessionId]);

  useEffect(() => {
    setCounter(null);
  }, [artifact.id]);

  useEffect(() => {
    const handler = (e: MessageEvent) => {
      const data = e.data as { type?: string; text?: unknown; summary?: unknown; detail?: unknown } | null;
      if (!data || e.source !== iframeRef.current?.contentWindow) return;
      if (data.type === "CODE_RUN" || data.type === "CODE_SUBMIT") {
        // 编程题：iframe 不能直接请求后端（带不上 Cookie），父页面代发后把 CODE_RESULT 回发给这个 iframe
        const req = parseCodeRequest(data);
        if (req) {
          void handleCodeRequest(req, {
            target: e.source as Window,
            sessionId: sessionRef.current ?? null,
            artifactId: artifact.id,
            onSubmitted: onCodeSubmitted,
          });
        }
      } else if (data.type === "WIDGET_EVENT") onWidgetEvent?.(artifact, data as WidgetEvent);
      else if (data.type === "WIDGET_PROGRESS" && typeof data.text === "string") {
        setCounter(data.text.slice(0, 40));
        onProgress?.(artifact.id, data.text);
      } else if (data.type === "WIDGET_STATE" && onState) {
        const state = parseWidgetState(data);
        if (state) onState(artifact.id, state);
      }
    };
    window.addEventListener("message", handler);
    return () => window.removeEventListener("message", handler);
  }, [artifact, onWidgetEvent, onProgress, onState, onCodeSubmitted]);

  const modality = modalityOf(artifact);
  const meta = MODALITY_META[modality];
  const h = height ?? (modality === "codelab" ? "680px" : "560px");

  return (
    <section aria-label={`${meta.label}：${artifact.title}`} className={cn("panel flex min-w-0 flex-col overflow-hidden", className)}>
      {!headless && (
        <div className="flex min-w-0 items-baseline gap-3 border-b border-line-soft px-5 py-3">
          <span className="shrink-0 text-[12px] text-ink-2">{meta.label}</span>
          <span className="min-w-0 flex-1 truncate text-[14px] font-bold">{artifact.title}</span>
          {(counter ?? materialCounter(artifact)) && (
            <span className="shrink-0 font-mono text-[12px] text-ink-2">{counter ?? materialCounter(artifact)}</span>
          )}
        </div>
      )}
      {artifact.kind === "html" && artifact.html ? (
        <iframe
          ref={iframeRef}
          key={artifact.id}
          title={artifact.title}
          srcDoc={artifact.html}
          sandbox="allow-scripts allow-forms allow-modals allow-popups"
          className="block w-full border-0 bg-panel"
          style={{ height: h }}
        />
      ) : artifact.kind === "material" && artifact.data ? (
        <MaterialView data={artifact.data as MaterialData} />
      ) : (
        <div className="px-5 py-6 text-[13px] text-ink-2">该类型（{artifact.kind}）的渲染器尚未接入。</div>
      )}
    </section>
  );
}

/** 接好 chat store 的 ArtifactFrame：学习事件、计数、工作区状态、编程提交都回到当前会话 */
export function ChatArtifactFrame(props: Omit<ArtifactFrameProps, "sessionId" | "onWidgetEvent" | "onProgress" | "onState" | "onCodeSubmitted">) {
  const sessionId = useChat((s) => s.session?.id ?? null);
  const reportWidgetEvent = useChat((s) => s.reportWidgetEvent);
  const setProgress = useChat((s) => s.setProgress);
  const setWorkspaceState = useChat((s) => s.setWorkspaceState);
  const reportCodeSubmit = useChat((s) => s.reportCodeSubmit);
  return (
    <ArtifactFrame
      {...props}
      sessionId={sessionId}
      onWidgetEvent={reportWidgetEvent}
      onProgress={setProgress}
      onState={setWorkspaceState}
      onCodeSubmitted={reportCodeSubmit}
    />
  );
}

function materialCounter(a: Artifact): string | null {
  if (a.kind !== "material") return null;
  const d = a.data as MaterialData | undefined;
  return d?.pages ? `${d.format_name ?? ""} · ${d.pages} 页`.replace(/^ · /, "") : null;
}

function formatSize(bytes?: number) {
  if (!bytes) return null;
  return bytes >= 1024 * 1024 ? `${(bytes / 1024 / 1024).toFixed(1)} MB` : `${Math.round(bytes / 1024)} KB`;
}

/** 讲义 / 习题文件：文件行（图标 / 文件名 / 页数 大小 / 下载）+ 每节一段大纲 */
export function MaterialView({ data }: { data: MaterialData }) {
  const Icon = data.format === "pptx" ? Presentation : FileText;
  const sub = [data.pages && `${data.pages} 页`, formatSize(data.size_bytes), data.subtitle].filter(Boolean).join(" · ");
  return (
    <div className="flex flex-col gap-4 px-5 pb-6 pt-4">
      <div className="flex items-center gap-3 rounded-md bg-bg px-3 py-2.5">
        <Icon className="size-[18px] shrink-0 text-ink-2" aria-hidden />
        <div className="min-w-0 flex-1">
          <div className="truncate text-[14px] font-medium">{data.filename}</div>
          {sub && <div className="truncate text-[12px] text-ink-2">{sub}</div>}
        </div>
        <a href={data.url} download={data.filename} className="btn btn-ink btn-sm">
          <Download className="size-4" aria-hidden />
          下载 {data.format_name}
        </a>
      </div>
      <ol className="m-0 flex list-none flex-col p-0">
        {data.sections.map((sec, i) => (
          <li key={i} className="border-b border-line-soft py-3.5 last:border-b-0">
            <div className="flex items-baseline gap-3 text-[15px] font-bold">
              <span className="font-mono text-[12px] font-normal text-ink-2">{String(i + 1).padStart(2, "0")}</span>
              {sec.heading}
            </div>
            <ul className="mt-2 list-disc space-y-1 pl-12 text-[14px] leading-[1.7]">
              {sec.bullets.map((b, j) => (
                <li key={j}>{b}</li>
              ))}
            </ul>
            {sec.notes && <p className="mb-0 ml-8 mt-2 rounded-md bg-bg px-3 py-2 text-[12px] leading-5 text-ink-2">讲者备注 · {sec.notes}</p>}
          </li>
        ))}
      </ol>
    </div>
  );
}
