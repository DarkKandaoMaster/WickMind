"use client";

// 节页用的内容块：
// - TopicNotes：讲义要点（GET /api/pack/topics/{id}/notes?pack_id=&profile_id= 的 markdown，按学段过滤；缓存键 pack/profile/topic；
//   接口没有时退回本节摘要 + 一句"小灯在右边讲了一遍"）；
// - ModalitySection：演示 / 绘本 / 练习 / 编程 一个分段 = 本会话里该模态的产物（多个时上方一行切换芯片）+ ChatArtifactFrame；
//   还没有产物时是一张说明卡 + 一个按钮（点了替学生对小灯说一句，小灯出的产物会自动落到这里；绘本是一张小灯卡）；
//   生成中：没有产物时画骨架，已有产物时等待条放上方、产物不动。看过的产物 iframe 切走后保持挂载（hidden），状态不丢。
// - TopicResources："资料"分段：预制资料（syllabus 的 resources[]）→ 教材出处（当前教材里映射到本知识点的课）→ 让小灯生成讲义 / 习题 / 课件。

import { useEffect, useRef, useState } from "react";
import { BookOpen, FileText, Globe, Link2, Presentation, Video, type LucideIcon } from "lucide-react";
import { api, type Artifact, type Topic, type TopicResource } from "@/lib/api";
import { Markdown } from "@/components/chat/markdown";
import { ChatArtifactFrame, useKeptFrames, useRevealOnce } from "@/components/workspace/artifact-frame";
import { LampCard, SectionHead } from "@/components/ui-kit";
import { MODALITY_META, modalityOf, type WorkspaceModality } from "@/lib/theme";
import { useChat } from "@/store/chat";
import { useLearning } from "@/store/learning";
import { cn } from "@/lib/utils";

const notesCache = new Map<string, string | null>();

/** 去掉讲义 md 开头那行 "# 5.5 标题"（页面上已经有标题了） */
function stripTitle(md: string): string {
  return md.replace(/^\s*#\s[^\n]*\n+/, "");
}

export function TopicNotes({ topic, className }: { topic: Topic; className?: string }) {
  const packId = useLearning((s) => s.packId);
  const profileId = useLearning((s) => s.profileId);
  const key = `${packId ?? ""}/${profileId ?? ""}/${topic.id}`;
  const [md, setMd] = useState<string | null | undefined>(() => notesCache.get(key));

  useEffect(() => {
    if (notesCache.has(key)) {
      setMd(notesCache.get(key));
      return;
    }
    let alive = true;
    setMd(undefined);
    api
      .notes(topic.id, { packId, profileId })
      .then((r) => {
        const text = r.markdown?.trim() ? stripTitle(r.markdown) : null;
        notesCache.set(key, text);
        if (alive) setMd(text);
      })
      .catch(() => {
        notesCache.set(key, null);
        if (alive) setMd(null);
      });
    return () => {
      alive = false;
    };
  }, [key, topic.id, packId, profileId]);

  return (
    <article className={cn("panel flex flex-col gap-4 px-5 py-6 md:px-8 md:py-7", className)}>
      {md === undefined ? (
        <div className="flex flex-col gap-3" aria-hidden>
          <div className="h-6 w-2/3 rounded-md shimmer" />
          <div className="h-24 rounded-md shimmer" />
          <div className="h-16 rounded-md shimmer" />
        </div>
      ) : md ? (
        <div className="prose-notes">
          <Markdown content={md} />
        </div>
      ) : (
        <>
          <h2 className="m-0 text-[18px] font-bold">本节要点</h2>
          <p className="m-0 text-[15px] leading-[1.8]">{topic.summary || "这一节的要点还没整理好。"}</p>
          <div className="flex items-start gap-3 rounded-md bg-bg px-4 py-3.5 text-[14px] leading-[1.7]">
            <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="var(--ink-2)" strokeWidth="1.8" aria-hidden className="mt-1 shrink-0">
              <path d="M12 20h9" />
              <path d="M16.5 3.5a2.1 2.1 0 0 1 3 3L7 19l-4 1 1-4z" />
            </svg>
            <span>
              <strong>怎么学：</strong>“问小灯”里小灯已经把这一节讲了一遍；对着教材把例子自己推一遍，卡在哪一步就直接问它。
            </span>
          </div>
        </>
      )}
    </article>
  );
}

export interface SectionCta {
  /** 按钮文字 */
  label: string;
  /** 点了替学生对小灯说的话 */
  text: string;
  /** 已经有产物时"再来一个"按钮的文字与要说的话（缺省同 text） */
  againLabel?: string;
  again?: string;
}

const EMPTY_COPY: Record<WorkspaceModality, string> = {
  animation: "打开就自动一步步讲，字幕跟着画面走；可以暂停、上一步 / 下一步、点进度条回看，有的还能换成自己的输入。",
  storybook: "小灯把这一节编成一本带插图的小绘本，一页一页翻着看，还能读给你听。",
  game: "闯关练习：一题一屏，答完马上看对错和解析，结算有星级，错题可以再练，结果记进学习记录。",
  codelab: "写一段代码，服务端编译运行、按测试用例判题；出错的行会标出来。",
  play: "动手玩一个小游戏，把这一节的道理亲手试一遍。",
  material: "小灯出的讲义 / 习题文件会放在这里，可以预览大纲、下载。",
};

/** 一个模态分段：产物切换芯片 + 产物（或生成中骨架 / 空态卡）。
 *  看过的产物 iframe 一直挂着（切芯片 / 切分段只是 hidden），生成中的等待条放在已有产物上方，不替换它。 */
export function ModalitySection({
  modality,
  artifacts,
  selectedId,
  onSelect,
  cta,
  frameHeight,
  visible = true,
}: {
  modality: WorkspaceModality;
  artifacts: Artifact[];
  selectedId: string | null;
  onSelect: (id: string) => void;
  cta?: SectionCta | null;
  /** iframe 高度（CSS 长度），节页按窗口算 */
  frameHeight?: string;
  /** 这个分段此刻是否显示（节页把各分段都挂着、用 hidden 切换） */
  visible?: boolean;
}) {
  const send = useChat((s) => s.send);
  const streaming = useChat((s) => !!s.streamingId);
  const status = useChat((s) => s.status);
  const ready = useChat((s) => !!s.session);
  const mine = artifacts.filter((a) => modalityOf(a) === modality);
  const active = mine.find((a) => a.id === selectedId) ?? mine.at(-1) ?? null;
  const kept = useKeptFrames(visible && active ? active.id : null, mine.map((a) => a.id));
  const making = !!status && !status.done && !status.failed && status.modality === modality;
  const meta = MODALITY_META[modality];
  const canAsk = ready && !streaming;
  // 讲解动画打开就自动播、控件条在 iframe 底部：它第一次在主栏露面时把整个面板滚进视口（每个产物只滚一次）
  const activeFrameRef = useRef<HTMLDivElement>(null);
  const revealId = modality === "animation" && visible && !making && active && kept.has(active.id) ? active.id : null;
  useRevealOnce(activeFrameRef, revealId);
  const statusLine = making && (
    <div className="flex min-w-0 items-center gap-2.5 text-[14px]">
      <span className="lamp-dots inline-flex shrink-0" aria-hidden>
        <span />
        <span />
        <span />
      </span>
      <span className="shrink-0 font-medium">{status!.text.replace(/[…\.]+$/u, "") || `小灯正在${meta.verb}`}</span>
      {status!.stageIndex >= 0 && status!.stages[status!.stageIndex] && (
        <span className="shrink-0 text-ink-2">· {status!.stages[status!.stageIndex]}</span>
      )}
      {status!.title && <span className="min-w-0 truncate text-ink-2">· {status!.title}</span>}
    </div>
  );

  return (
    <div className="flex flex-col gap-3">
      {mine.length > 1 && (
        <div role="tablist" aria-label={`本节的${meta.label}`} className="flex flex-wrap gap-1.5">
          {mine.map((a, i) => {
            const on = a.id === active?.id;
            return (
              <button
                key={a.id}
                type="button"
                role="tab"
                aria-selected={on}
                onClick={() => onSelect(a.id)}
                className={cn(
                  "inline-flex h-8 max-w-[280px] cursor-pointer items-center gap-1.5 rounded-md border px-2.5 text-[13px]",
                  on ? "border-ink bg-ink text-white" : "border-btn-line bg-panel text-ink hover:bg-chip",
                )}
              >
                <span className="font-mono text-[12px] opacity-80">{i + 1}</span>
                <span className="truncate">{a.title}</span>
              </button>
            );
          })}
        </div>
      )}

      {making &&
        (active ? (
          // 已经有产物：等待条放在上方，下面的产物照常可用（新产物到了页面会自动选中它）
          <section className="panel px-5 py-3.5" aria-busy="true">
            {statusLine}
          </section>
        ) : (
          <section className="panel flex flex-col gap-4 px-5 py-6" aria-busy="true">
            {statusLine}
            <div className="rounded-md shimmer" style={{ height: frameHeight ? `min(${frameHeight}, 420px)` : 320 }} />
          </section>
        ))}

      {mine
        .filter((a) => kept.has(a.id))
        .map((a) => (
          <div key={a.id} hidden={a.id !== active?.id} ref={a.id === active?.id ? activeFrameRef : undefined}>
            <ChatArtifactFrame artifact={a} height={frameHeight} active={visible && a.id === active?.id} />
          </div>
        ))}

      {active || making ? null : modality === "storybook" ? (
        <LampCard
          title="小灯讲故事"
          className="max-w-[560px]"
          actions={
            cta && (
              <button type="button" className="btn btn-amber" disabled={!canAsk} onClick={() => void send(cta.text)}>
                <BookOpen className="size-4" aria-hidden />
                {cta.label}
              </button>
            )
          }
        >
          {EMPTY_COPY.storybook}
        </LampCard>
      ) : (
        <section className="panel flex flex-col gap-2.5 px-5 py-5">
          <h2 className="m-0 flex items-center gap-2 text-[14px] font-bold">
            <meta.icon className="size-4 text-ink-2" aria-hidden />
            {meta.label}
          </h2>
          <p className="m-0 text-[13px] leading-[1.6] text-ink-2">{EMPTY_COPY[modality]}</p>
          {cta && (
            <button type="button" className="btn btn-ink btn-sm mt-1 self-start" disabled={!canAsk} onClick={() => void send(cta.text)}>
              {cta.label}
            </button>
          )}
        </section>
      )}

      {active && !making && cta && (
        <div className="flex flex-wrap items-center gap-2 text-[12px] text-ink-2">
          <span>想换一个？</span>
          <button type="button" className="pill" disabled={!canAsk} onClick={() => void send(cta.again ?? cta.text)}>
            {cta.againLabel ?? "再来一个"}
          </button>
        </div>
      )}
    </div>
  );
}

const RESOURCE_KIND: Record<string, { label: string; icon: LucideIcon }> = {
  video: { label: "视频", icon: Video },
  pdf: { label: "PDF", icon: FileText },
  html: { label: "网页", icon: Globe },
  link: { label: "链接", icon: Link2 },
  pptx: { label: "课件", icon: Presentation },
};

/** "资料"分段：预制资料 → 教材出处 → 让小灯生成（按 profile.modalities 含 material 显示）+ 小灯已经出过的讲义 / 习题 */
export function TopicResources({
  topicTitle,
  resources,
  textbookLessons,
  materialOn,
  artifacts,
}: {
  topicTitle: string;
  resources: TopicResource[];
  /** 当前教材里映射到本知识点的课，每条一行"版本 · 册 · 课号 课名 · 第 x 页" */
  textbookLessons: string[];
  materialOn: boolean;
  artifacts: Artifact[];
}) {
  const send = useChat((s) => s.send);
  const streaming = useChat((s) => !!s.streamingId);
  const status = useChat((s) => s.status);
  const ready = useChat((s) => !!s.session);
  const canAsk = ready && !streaming;
  const materials = artifacts.filter((a) => modalityOf(a) === "material");
  const making = !!status && !status.done && !status.failed && status.modality === "material";
  const asks = [
    { label: "讲义（Word）", icon: FileText, text: `把「${topicTitle}」整理成一份 Word 讲义` },
    { label: "习题（Word）", icon: FileText, text: `出一份「${topicTitle}」的 Word 习题，带答案和解析` },
    { label: "课件（PPT）", icon: Presentation, text: `做一份「${topicTitle}」的 PPT 课件提纲` },
  ];

  return (
    <div className="flex flex-col gap-4">
      <section className="panel flex flex-col gap-5 px-5 py-5">
        {resources.length > 0 && (
          <div className="flex flex-col gap-2">
            <SectionHead title="学习资料" count={resources.length} />
            <ul className="m-0 flex list-none flex-col p-0">
              {resources.map((r) => {
                const k = RESOURCE_KIND[r.kind] ?? { label: r.kind, icon: Link2 };
                return (
                  <li key={`${r.kind}:${r.url}`} className="border-b border-line-soft last:border-b-0">
                    <a
                      href={r.url}
                      target="_blank"
                      rel="noreferrer"
                      className="flex items-center gap-3 py-2.5 text-[14px] text-ink no-underline hover:bg-bg"
                    >
                      <span className="inline-flex size-8 shrink-0 items-center justify-center rounded-md bg-chip">
                        <k.icon className="size-4 text-ink-2" aria-hidden />
                      </span>
                      <span className="flex min-w-0 flex-1 flex-col">
                        <span className="truncate font-medium">{r.title}</span>
                        {r.note && <span className="truncate text-[12px] text-ink-2">{r.note}</span>}
                      </span>
                      <span className="chip shrink-0">{k.label}</span>
                      <span className="shrink-0 text-[13px] text-ink-2">打开 ›</span>
                    </a>
                  </li>
                );
              })}
            </ul>
          </div>
        )}

        {textbookLessons.length > 0 && (
          <div className="flex flex-col gap-2">
            <SectionHead title="教材出处" />
            <ul className="m-0 flex list-none flex-col gap-1.5 p-0">
              {textbookLessons.map((line) => (
                <li key={line} className="flex items-center gap-2.5 text-[14px]">
                  <BookOpen className="size-4 shrink-0 text-ink-2" aria-hidden />
                  <span className="min-w-0">{line}</span>
                </li>
              ))}
            </ul>
            <p className="m-0 text-[12px] text-ink-2">小灯回答里的“出处”也会写到教材的课和页码。</p>
          </div>
        )}

        {materialOn && (
          <div className="flex flex-col gap-2">
            <SectionHead title="让小灯生成" />
            <p className="m-0 text-[13px] leading-[1.6] text-ink-2">按这一节的内容现做一份可下载的资料，做好后在下面预览大纲、下载。</p>
            <div className="flex flex-wrap gap-2">
              {asks.map((a) => (
                <button key={a.label} type="button" className="btn btn-sm" disabled={!canAsk} onClick={() => void send(a.text)}>
                  <a.icon className="size-4 text-ink-2" aria-hidden />
                  {a.label}
                </button>
              ))}
            </div>
          </div>
        )}

        {resources.length === 0 && textbookLessons.length === 0 && !materialOn && (
          <p className="m-0 text-[13px] text-ink-2">这一节还没有资料，有问题直接问小灯。</p>
        )}
      </section>

      {making && (
        <section className="panel flex items-center gap-2.5 px-5 py-4 text-[14px]" aria-busy="true">
          <span className="lamp-dots inline-flex" aria-hidden>
            <span />
            <span />
            <span />
          </span>
          <span className="font-medium">{status!.text.replace(/[…\.]+$/u, "") || "小灯正在整理资料"}</span>
          {status!.title && <span className="min-w-0 truncate text-ink-2">· {status!.title}</span>}
        </section>
      )}
      {[...materials].reverse().map((a) => (
        <ChatArtifactFrame key={a.id} artifact={a} />
      ))}
    </div>
  );
}
