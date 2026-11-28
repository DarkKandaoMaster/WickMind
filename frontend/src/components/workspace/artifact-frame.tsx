"use client";

// 产物渲染器（课堂版起取代"桌上一张纸"的 workspace-panel）：一个产物 = 一块白面板，
// 面板头 = 模态名（弱色）+ 产物名（粗）+ 右侧等宽计数（iframe 发 WIDGET_PROGRESS {text}），下面是产物本身：
//   html 类 = sandbox iframe（srcDoc，没有 allow-same-origin，origin 是 "null"）；material 类 = 文件行 + 大纲。
// iframe ↔ 父页面的 postMessage 约定与原来相同（只认当前 iframe 窗口发来的消息）：
//   父页面另发 WIDGET_VISIBILITY 告知 iframe 显示 / 隐藏（隐藏时绘本停止朗读、讲解动画暂停；字段见下面"演示朗读桥"）。
//   WIDGET_EVENT → onWidgetEvent（写学习记录；第三个参数 reply(state) 回发 SET_WIDGET_STATE {state} 给这个 iframe，
//   比如练习结算后把后端算的真实掌握度推回去）；WIDGET_PROGRESS → 计数；WIDGET_STATE → onState（随下一句话带给小灯）；
//   CODE_RUN / CODE_SUBMIT → 父页面代发 /api/code/run|submit，再回 CODE_RESULT（code-bridge.ts），提交回包交给 onCodeSubmitted。
// 节页 / 自由提问页都可以直接用；ChatArtifactFrame 是接好 chat store 的版本。
// 页面切分段 / 切产物时不卸载 iframe（useKeptFrames + hidden），隐藏着的 frame 传 active=false，不往 workspaceState 上报。
// 演示朗读桥（lib/narration.ts）：iframe 加载完成（onLoad）与可见性 / 语音开关变化时发
//   WIDGET_VISIBILITY {visible, narration:{voice}}（voice = 当前学段 profile.modalities 含 voice）；
//   iframe 发 NARRATE {seq, text, rate?} → 父页面朗读、读完回 NARRATE_DONE {seq, ok}；NARRATE_STOP → 停读；
//   NARRATE_PREFETCH {texts} → 预热后端 TTS。iframe 隐藏 / 卸载 / 换产物时停掉它的朗读；全页同一时刻只有一路朗读。
//   产物 data.voice_lines（{台词: 预合成 mp3 URL}，游戏版小游戏）命中的台词直接播 mp3，见 narration.ts。

import { useCallback, useEffect, useRef, useState, type RefObject } from "react";
import { Download, FileText, Presentation } from "lucide-react";
import type { Artifact, JudgeResult, MaterialData, WidgetEvent, WorkspaceState } from "@/lib/api";
import { MODALITY_META, modalityOf } from "@/lib/theme";
import { useChat } from "@/store/chat";
import { useLearning } from "@/store/learning";
import { narrate, prefetchNarration, stopNarration, voiceLinesOf, warmVoiceLines } from "@/lib/narration";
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
  /** iframe 高度（CSS 长度）；默认按模态给：演示 640、编程 680、其余 560 */
  height?: string;
  /** 不画面板头（外面自己写了标题） */
  headless?: boolean;
  className?: string;
  /** 是否是页面上当前可见的产物（默认 true）。隐藏着保持挂载的 frame 传 false：WIDGET_STATE 先攒着最新一条，
   *  变回可见时再交给 onState，免得隐藏的产物把摘要带给小灯；WIDGET_EVENT / 计数 / 代码运行照常 */
  active?: boolean;
  /** 演示要不要朗读字幕（缺省 = 当前学段 profile 开了 voice 模态） */
  voice?: boolean;
  onWidgetEvent?: (artifact: Artifact, ev: WidgetEvent, reply: (state: Record<string, unknown>) => void) => void;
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
  active = true,
  voice: voiceProp,
  onWidgetEvent,
  onProgress,
  onState,
  onCodeSubmitted,
}: ArtifactFrameProps) {
  const iframeRef = useRef<HTMLIFrameElement>(null);
  const [counter, setCounter] = useState<string | null>(null);
  const learnVoice = useLearning((s) => s.profile?.modalities.includes("voice") ?? false);
  const voice = voiceProp ?? learnVoice;
  const voiceRef = useRef(voice);
  /** 这个产物 iframe 的窗口（卸载后 contentWindow 已经是 null，停朗读要用记下来的） */
  const winRef = useRef<Window | null>(null);
  const sessionRef = useRef(sessionId);
  useEffect(() => {
    sessionRef.current = sessionId;
  }, [sessionId]);
  // 隐藏期间收到的最新 WIDGET_STATE，变回可见时补交
  const activeRef = useRef(active);
  const pendingState = useRef<WorkspaceState | null>(null);
  /** 告诉 iframe 自己被藏起来 / 露出来了、要不要朗读（绘本据此停朗读，讲解动画据此暂停 / 决定朗读；其它模板可忽略） */
  const postVisibility = useCallback(() => {
    const win = iframeRef.current?.contentWindow;
    if (!win) return;
    winRef.current = win;
    win.postMessage({ type: "WIDGET_VISIBILITY", visible: activeRef.current, narration: { voice: voiceRef.current } }, "*");
  }, []);

  useEffect(() => {
    activeRef.current = active;
    voiceRef.current = voice;
    if (active && pendingState.current && onState) {
      onState(artifact.id, pendingState.current);
      pendingState.current = null;
    }
    // 藏起来了 / 关了语音：停掉这个 iframe 的朗读
    const win = winRef.current ?? iframeRef.current?.contentWindow ?? null;
    if (win && (!active || !voice)) stopNarration(win);
    postVisibility();
  }, [active, voice, artifact.id, onState, postVisibility]);

  // 有预合成配音的产物：开语音时先把 mp3 取进缓存，第一句也不用等
  useEffect(() => {
    if (voice) warmVoiceLines(voiceLinesOf(artifact));
  }, [artifact, voice]);

  useEffect(() => {
    setCounter(null);
    // 换产物（iframe 跟着换）/ 卸载：停掉旧 iframe 的朗读
    const ref = winRef;
    return () => {
      if (ref.current) stopNarration(ref.current);
      ref.current = null;
    };
  }, [artifact.id]);

  useEffect(() => {
    const handler = (e: MessageEvent) => {
      const data = e.data as
        | { type?: string; text?: unknown; summary?: unknown; detail?: unknown; seq?: unknown; rate?: unknown; texts?: unknown }
        | null;
      if (!data || !e.source || e.source !== iframeRef.current?.contentWindow) return;
      if (data.type === "NARRATE") {
        // 演示朗读：只给当前可见的 iframe 读（隐藏的直接回 ok:false）
        const win = e.source as Window;
        winRef.current = win;
        narrate(win, data.seq, data.text, data.rate, voiceRef.current && activeRef.current, voiceLinesOf(artifact));
        return;
      }
      if (data.type === "NARRATE_STOP") {
        stopNarration(e.source as Window);
        return;
      }
      if (data.type === "NARRATE_PREFETCH") {
        prefetchNarration(data.texts, voiceRef.current, voiceLinesOf(artifact));
        return;
      }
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
      } else if (data.type === "WIDGET_EVENT") {
        const target = e.source as Window;
        onWidgetEvent?.(artifact, data as WidgetEvent, (state) => {
          try {
            target.postMessage({ type: "SET_WIDGET_STATE", state }, "*");
          } catch {
            /* iframe 已经换掉了 */
          }
        });
      }
      else if (data.type === "WIDGET_PROGRESS" && typeof data.text === "string") {
        setCounter(data.text.slice(0, 40));
        onProgress?.(artifact.id, data.text);
      } else if (data.type === "WIDGET_STATE" && onState) {
        const state = parseWidgetState(data);
        if (!state) return;
        if (activeRef.current) onState(artifact.id, state);
        else pendingState.current = state;
      }
    };
    window.addEventListener("message", handler);
    return () => window.removeEventListener("message", handler);
  }, [artifact, onWidgetEvent, onProgress, onState, onCodeSubmitted]);

  const modality = modalityOf(artifact);
  const meta = MODALITY_META[modality];
  const h = height ?? (modality === "codelab" ? "680px" : modality === "animation" ? "640px" : "560px");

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
          onLoad={postVisibility}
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
  // 朗读开关按会话自己的学段（会话还没加载完时退回账号当前学段）
  const sessionVoice = useChat((s) => (s.profile ? s.profile.modalities.includes("voice") : undefined));
  return (
    <ArtifactFrame
      voice={sessionVoice}
      {...props}
      sessionId={sessionId}
      onWidgetEvent={reportWidgetEvent}
      onProgress={setProgress}
      onState={setWorkspaceState}
      onCodeSubmitted={reportCodeSubmit}
    />
  );
}

/** 同一页面里保持挂载的产物：看过的 html 产物 iframe 切走后不卸载（hidden 藏起来），回来时代码 / 做题进度 / 播放位置都还在。
 *  只挂"露过面"的（没露过面的不在 display:none 里初始化，免得产物按 0 宽量尺寸），最多留最近 limit 个。
 *  visibleId = 此刻可见的产物 id（所在分段没显示时传 null）；ids = 当前会话里还存在的产物 id。返回要挂载的 id 集合。 */
export function useKeptFrames(visibleId: string | null, ids: readonly string[], limit = 8): Set<string> {
  const [kept, setKept] = useState<string[]>([]);
  useEffect(() => {
    if (!visibleId) return;
    setKept((k) => (k.at(-1) === visibleId ? k : [...k.filter((x) => x !== visibleId), visibleId].slice(-limit)));
  }, [visibleId, limit]);
  const all = visibleId && kept.at(-1) !== visibleId ? [...kept.filter((x) => x !== visibleId), visibleId].slice(-limit) : kept;
  return new Set(all.filter((id) => ids.includes(id)));
}

/** 顶栏 56 高 + 留一点缝：滚动后产物面板顶边落在这里 */
const REVEAL_TOP = 56 + 12;

/** 讲解动画的控件条在 iframe 底部：它第一次露面时如果没整个落在视口里，就把面板平滑滚到顶栏下面。
 *  每个产物 id 只滚一次（之后学生自己滚了就不再抢）；元素藏着（0 高）时不算露面，等它真显示出来再做。
 *  id 传 null = 此刻不需要（分段没显示 / 还在生成 / 不是演示）。 */
export function useRevealOnce(ref: RefObject<HTMLElement | null>, id: string | null) {
  const done = useRef<Set<string>>(new Set());
  useEffect(() => {
    if (!id || done.current.has(id)) return;
    const raf = requestAnimationFrame(() => {
      const el = ref.current;
      if (!el) return;
      const r = el.getBoundingClientRect();
      if (r.height === 0) return;
      done.current.add(id);
      // < 768 底部有 64 高的标签栏
      const viewBottom = window.innerHeight - (window.innerWidth < 768 ? 64 : 0) - 8;
      if (r.top >= REVEAL_TOP && r.bottom <= viewBottom) return;
      const reduce = window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
      window.scrollTo({ top: Math.max(0, window.scrollY + r.top - REVEAL_TOP), behavior: reduce ? "auto" : "smooth" });
    });
    return () => cancelAnimationFrame(raf);
  }, [id, ref]);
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
