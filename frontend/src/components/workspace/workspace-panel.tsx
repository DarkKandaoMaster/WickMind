"use client";

// 工作区 = 桌上一张纸（v2）：--desk 桌面底，纸面居中最大宽 760、圆角 6、纸面阴影。
// 纸面顶部：衬线弱色模态名 + 衬线粗体产物名 + 右侧等宽计数（iframe 发 WIDGET_PROGRESS {text} 更新，收不到就不显示），
// 下面一条细线；再下面是产物本身（html 类 = sandbox iframe，material 类 = 原生组件）。
// 没有选项卡、没有"新窗口打开"；同一会话多个产物时，纸下方一行"‹ 本节上一个：动画 · xxx"切换。
// 生成中：动画（status 带 partial）画"纸面上的动画草稿"（AnimationDraft，真实字符进度 + 随阶段变化的线稿），其它模态画通用骨架。

import { useEffect, useRef } from "react";
import { ChevronLeft, ChevronRight, Download, FileText, Presentation } from "lucide-react";
import type { Artifact, LessonStepDef, MaterialData, StatusPartial, WidgetEvent, WorkspaceState } from "@/lib/api";
import { activeArtifactOf, useChat, type WaitingStatus } from "@/store/chat";
import { handleCodeRequest, parseCodeRequest } from "./code-bridge";
import { MODALITY_META, modalityOf, type WorkspaceModality } from "@/lib/theme";
import { EXPANDED_THRESHOLD, partialPercent, writtenCounter } from "@/lib/waiting";
import { Mascot } from "@/components/mascot";
import { cn } from "@/lib/utils";

interface Props {
  artifacts: Artifact[];
  activeId: string | null;
  /** 生成中的等待态：预计 ≥ 20 s 或有阶段信息时纸面上画骨架 */
  status?: WaitingStatus | null;
  /** 上课会话：切换行写"本节上一个"，空纸面列出本节步骤 */
  lessonSteps?: (LessonStepDef & { state?: string })[] | null;
  /** 纸面右上角计数（按产物 id） */
  progress: Record<string, string>;
  onSelect: (id: string) => void;
  onProgress: (artifactId: string, text: string) => void;
  /** 产物里的运行器（练习 / 代码 / 演示）上报事件时回调；用于写学习记录 */
  onWidgetEvent?: (artifact: Artifact, ev: WidgetEvent) => void;
  /** 产物上报的实时状态（WIDGET_STATE），随下一句话发给小灯 */
  onState?: (artifactId: string, state: WorkspaceState) => void;
}

/** 把 iframe 发来的 WIDGET_STATE 收拾成 {summary, detail}：只留字符串，限长，防止产物乱发把请求撑大 */
function parseWidgetState(data: { summary?: unknown; detail?: unknown }): WorkspaceState | null {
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

/** 生成器正在做的东西要不要在纸面上画骨架 */
export function showsSkeleton(status?: WaitingStatus | null): boolean {
  const pending = status && !status.done && !status.failed ? status : null;
  return !!pending && (!!pending.partial || pending.stages.length > 0 || (pending.expected !== null && pending.expected >= EXPANDED_THRESHOLD));
}

export function WorkspacePanel({ artifacts, activeId, status, lessonSteps, progress, onSelect, onProgress, onWidgetEvent, onState }: Props) {
  const active = activeArtifactOf(artifacts, activeId);
  const iframeRef = useRef<HTMLIFrameElement>(null);
  const skeleton = showsSkeleton(status);

  // sandbox iframe 的 origin 是 "null"，只认来自当前 iframe 窗口的消息
  useEffect(() => {
    const handler = (e: MessageEvent) => {
      const data = e.data as { type?: string; text?: unknown; summary?: unknown; detail?: unknown } | null;
      if (!data || !active || e.source !== iframeRef.current?.contentWindow) return;
      if (data.type === "CODE_RUN" || data.type === "CODE_SUBMIT") {
        // 编程题：iframe 不能直接请求后端，父页面代发后把 CODE_RESULT 回发给这个 iframe
        const req = parseCodeRequest(data);
        const target = e.source as Window;
        const chat = useChat.getState();
        if (req) {
          void handleCodeRequest(req, {
            target,
            sessionId: chat.session?.id ?? null,
            artifactId: active.id,
            onSubmitted: (res) => useChat.getState().reportCodeSubmit(res),
          });
        }
      } else if (data.type === "WIDGET_EVENT") onWidgetEvent?.(active, data as WidgetEvent);
      else if (data.type === "WIDGET_PROGRESS" && typeof data.text === "string") onProgress(active.id, data.text);
      else if (data.type === "WIDGET_STATE" && onState) {
        const state = parseWidgetState(data);
        if (state) onState(active.id, state);
      }
    };
    window.addEventListener("message", handler);
    return () => window.removeEventListener("message", handler);
  }, [active, onWidgetEvent, onProgress, onState]);

  const idx = active ? artifacts.findIndex((a) => a.id === active.id) : -1;
  const prev = idx > 0 ? artifacts[idx - 1] : null;
  const next = idx >= 0 && idx < artifacts.length - 1 ? artifacts[idx + 1] : null;
  const scope = lessonSteps ? "本节" : "";

  return (
    <section aria-label="工作区" className="flex h-full min-w-0 flex-1 flex-col items-center gap-3.5 bg-desk px-8 pb-5 pt-7">
      <div className="flex min-h-0 w-full max-w-[760px] flex-1 flex-col overflow-hidden rounded-[6px] bg-card shadow-paper">
        {skeleton ? (
          status!.partial ? <AnimationDraft status={status!} /> : <Skeleton status={status!} />
        ) : active ? (
          // 产物到了：草稿纸面换成成品并淡入（key 换了才重播，切换产物时同样平滑）
          <div key={active.id} className="flex min-h-0 flex-1 flex-col animate-in fade-in-0 duration-500">
            <PaperHeader
              modality={MODALITY_META[modalityOf(active)].label}
              title={active.title}
              counter={progress[active.id] ?? materialCounter(active)}
            />
            <ArtifactView artifact={active} iframeRef={iframeRef} />
          </div>
        ) : (
          <EmptyPaper steps={lessonSteps} />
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
function EmptyPaper({ steps }: { steps?: (LessonStepDef & { state?: string })[] | null }) {
  const visual = (steps ?? []).filter((s) => s.kind !== "explain" && s.kind !== "summary" && s.state !== "done");
  const explaining = (steps ?? []).find((s) => s.state === "current")?.kind === "explain";
  return (
    <div className="flex flex-1 flex-col items-center justify-center gap-4 px-11 py-9 text-center">
      <Mascot size={56} halo />
      <p className="font-serif text-[20px] font-semibold">这张纸先空着</p>
      <p className="max-w-[360px] text-[14px] leading-[1.7] text-muted-foreground">
        {visual.length > 0
          ? `这一节的${visual.map((s) => s.label).join("、")}会出现在这里。${explaining ? "先在左边听小灯讲一讲。" : "跟小灯说一声就开始。"}`
          : "小灯做的算法演示、练习、编程题会出现在这里。"}
      </p>
    </div>
  );
}

/** 生成中的纸面骨架：shimmer 1.6 s，与头像脉动同步 */
function Skeleton({ status }: { status: WaitingStatus }) {
  const stage = status.stageIndex >= 0 ? status.stages[status.stageIndex] : null;
  const label = MODALITY_META[status.modality as WorkspaceModality]?.label;
  return (
    <div className="flex flex-1 flex-col gap-5 px-11 py-9">
      <div className="flex items-baseline gap-3 border-b border-border-soft pb-4">
        {label && <span className="shrink-0 font-serif text-[15px] text-muted-foreground">{label}</span>}
        {status.title ? (
          <span className="min-w-0 flex-1 truncate font-serif text-[22px] font-bold">{status.title}</span>
        ) : (
          <span className="h-6 w-1/3 rounded-md shimmer" />
        )}
      </div>
      <div className="relative flex flex-1 items-center justify-center rounded-md border border-dashed">
        <div className="absolute inset-6 flex items-end justify-center gap-6 opacity-40" aria-hidden>
          {[40, 70, 55, 30, 60].map((h, i) => (
            <div key={i} className="w-12 rounded-t-md shimmer" style={{ height: `${h}%` }} />
          ))}
        </div>
        <div className="relative flex flex-col items-center">
          <span className="flex size-14 items-center justify-center rounded-full bg-card glow-ring-pulse">
            <Mascot size={40} />
          </span>
          <p className="mt-3 font-serif text-[16px] font-semibold">
            {stage ? `小灯正在${stage}` : status.text.replace(/[…\.]+$/u, "")}
            {status.detail && <span className="ml-1 font-mono text-[13px] font-normal text-foreground-2">{status.detail}</span>}
            ……
          </p>
          <p className="mt-1 text-[13px] text-muted-foreground">会一次做完，不会半途出现</p>
        </div>
      </div>
      <div className="flex gap-2">
        <div className="h-10 flex-1 rounded-xl shimmer" />
        <div className="h-10 w-28 rounded-xl shimmer" />
      </div>
    </div>
  );
}

/**
 * 动画生成中的纸面草稿（status 带 partial 时）：纸面顶部 = 模态名 + 产物标题 + 等宽"已写 8.2k / ≈13k"，
 * 顶部细线是真实进度（已写 / 估计总量，封顶 92%）；主体是一张随写作阶段变化的线稿：
 * 画布框（搭画面后变实线）→ 柱子与说明条上色（上色后填主色浅底）→ 控件条（写动作时变成实心按钮）。
 * 正在写的那一块有一道 1.6 s 的高光扫过，与头像脉动同步。
 */
function AnimationDraft({ status }: { status: WaitingStatus }) {
  const p = status.partial!;
  const label = MODALITY_META[status.modality as WorkspaceModality]?.label ?? "算法演示";
  const pct = partialPercent(p);
  const phaseLabel = p.phase_label ?? "写作";
  return (
    <div className="flex min-h-0 flex-1 flex-col" aria-busy="true" aria-label={`${label}草稿：${phaseLabel}`}>
      <div className="relative mx-11 mt-9 flex shrink-0 items-baseline gap-3 border-b border-border-soft pb-4">
        <span className="shrink-0 font-serif text-[15px] text-muted-foreground">{label}</span>
        {status.title ? (
          <span className="min-w-0 flex-1 truncate font-serif text-[22px] font-bold">{status.title}</span>
        ) : (
          <span className="h-6 w-1/3 self-center rounded-md shimmer" />
        )}
        <span className="shrink-0 font-mono text-[13px] text-muted-foreground">{writtenCounter(p)}</span>
        <span
          className="absolute -bottom-px left-0 h-0.5 rounded-full bg-glow-deep transition-[width] duration-700 ease-linear"
          style={{ width: `${pct}%` }}
          aria-hidden
        />
      </div>
      <div className="flex min-h-0 flex-1 flex-col px-8 pb-6 pt-4">
        <DraftSketch partial={p} />
        <div className="mt-3 flex shrink-0 items-center gap-3 px-3">
          <span className="flex size-8 shrink-0 items-center justify-center rounded-full bg-card glow-ring-pulse">
            <Mascot size={24} />
          </span>
          <p className="min-w-0 flex-1 truncate text-[14px]">
            <span className="font-serif font-semibold">小灯正在{phaseLabel}……</span>
            <span className="ml-2 text-muted-foreground">
              {p.headline ? `刚写到“${p.headline}”` : "演示写完才会动起来，先看看草稿"}
            </span>
          </p>
          <span className="shrink-0 font-mono text-[12px] text-muted-foreground">{pct}%</span>
        </div>
      </div>
    </div>
  );
}

const BARS = [0.42, 0.72, 0.56, 0.3, 0.64];

/** 草稿线稿（viewBox 640×400，随容器等比缩放）。颜色全走主题 token（fill-* / stroke-* 类）。 */
function DraftSketch({ partial }: { partial: StatusPartial }) {
  const seen = new Set(partial.seen ?? []);
  const cur = partial.phase;
  const framed = seen.has("layout") || seen.has("style") || cur === "layout";
  const colored = seen.has("style");
  const scripted = seen.has("script");
  const sheen = "url(#draft-sheen)";
  // 画布区：x 24..616，y 16..252
  const baseY = 232;
  const barW = 56;
  const gap = 28;
  const startX = 320 - (BARS.length * barW + (BARS.length - 1) * gap) / 2;
  return (
    <svg viewBox="0 0 640 400" preserveAspectRatio="xMidYMin meet" className="min-h-0 w-full flex-1" aria-hidden>
      <defs>
        <linearGradient id="draft-sheen" x1="0" y1="0" x2="1" y2="0">
          <stop offset="0" stopColor="#fff" stopOpacity="0" />
          <stop offset="0.5" stopColor="#fff" stopOpacity="0.75" />
          <stop offset="1" stopColor="#fff" stopOpacity="0" />
          <animateTransform attributeName="gradientTransform" type="translate" from="-1 0" to="1 0" dur="1.6s" repeatCount="indefinite" />
        </linearGradient>
      </defs>

      {/* 画布框：搭画面之后变实线 */}
      <rect
        x="24" y="16" width="592" height="236" rx="12"
        className={cn("fill-card stroke-border transition-all duration-500", framed ? "" : "opacity-70")}
        strokeWidth="1.5"
        strokeDasharray={framed ? undefined : "8 7"}
      />
      {/* 柱子：上色前是桌面色的空位，上色后填主色（第二根用暖光表示"正在比较"） */}
      {BARS.map((h, i) => {
        const x = startX + i * (barW + gap);
        const bh = h * 190;
        return (
          <rect
            key={i}
            x={x} y={baseY - bh} width={barW} height={bh} rx="8"
            className={cn(
              "transition-all duration-700",
              colored ? (i === 1 ? "fill-glow" : "fill-primary") : "fill-desk",
              colored && i !== 1 && "opacity-60",
            )}
          />
        );
      })}
      {(cur === "layout" || cur === "style") && <rect x="24" y="16" width="592" height="236" rx="12" fill={sheen} />}

      {/* 说明条 */}
      <rect
        x="24" y="272" width="592" height="46" rx="10"
        className={cn("transition-all duration-700", colored ? "fill-primary-soft" : "fill-desk")}
      />
      {partial.headline ? (
        <text x="44" y="301" className={cn("font-sans text-[15px]", colored ? "fill-primary-deep" : "fill-muted-foreground")}>
          {partial.headline.length > 34 ? `${partial.headline.slice(0, 34)}…` : partial.headline}
        </text>
      ) : (
        <rect x="44" y="289" width="260" height="12" rx="6" className="fill-card opacity-70" />
      )}
      {cur === "style" && <rect x="24" y="272" width="592" height="46" rx="10" fill={sheen} />}

      {/* 控件条：写动作前是虚线空位，写动作时变实（墨色主按钮 + 描边次按钮） */}
      {[
        { x: 24, w: 104, text: "开始", main: true },
        { x: 140, w: 88, text: "单步", main: false },
        { x: 240, w: 88, text: "重置", main: false },
      ].map((b) => (
        <g key={b.text}>
          <rect
            x={b.x} y="338" width={b.w} height="42" rx="12"
            className={cn(scripted ? (b.main ? "fill-foreground" : "fill-card stroke-border") : "fill-transparent stroke-border")}
            strokeWidth="1.5"
            strokeDasharray={scripted ? undefined : "6 6"}
          />
          {scripted && (
            <text
              x={b.x + b.w / 2} y="364" textAnchor="middle"
              className={cn("font-sans text-[14px] font-semibold", b.main ? "fill-white" : "fill-foreground")}
            >
              {b.text}
            </text>
          )}
        </g>
      ))}
      <rect
        x="452" y="354" width="164" height="10" rx="5"
        className={cn("transition-all duration-500", scripted ? "fill-primary opacity-40" : "fill-desk")}
      />
      {cur === "script" && <rect x="24" y="338" width="592" height="42" rx="12" fill={sheen} />}
    </svg>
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
