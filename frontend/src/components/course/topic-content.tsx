"use client";

// 节页 / 做作业页共用的内容块：
// - TopicNotes：讲义要点（GET /api/pack/topics/{id}/notes 的 markdown；接口没有时退回本节摘要 + 一句"小灯在右边讲了一遍"）；
// - ModalitySection：算法演示 / 练习 / 编程 一个分段 = 本会话里该模态的产物（多个时上方一行切换芯片）+ ChatArtifactFrame；
//   还没有产物时是一张说明卡 + 一个按钮（点了替学生对小灯说一句，小灯出的产物会自动落到这里）；生成中画骨架。

import { useEffect, useState } from "react";
import { api, type Artifact, type Topic } from "@/lib/api";
import { Markdown } from "@/components/chat/markdown";
import { ChatArtifactFrame } from "@/components/workspace/artifact-frame";
import { MODALITY_META, modalityOf, type WorkspaceModality } from "@/lib/theme";
import { useChat } from "@/store/chat";
import { cn } from "@/lib/utils";

const notesCache = new Map<string, string | null>();

/** 去掉讲义 md 开头那行 "# 5.5 标题"（页面上已经有标题了） */
function stripTitle(md: string): string {
  return md.replace(/^\s*#\s[^\n]*\n+/, "");
}

export function TopicNotes({ topic, className }: { topic: Topic; className?: string }) {
  const [md, setMd] = useState<string | null | undefined>(() => notesCache.get(topic.id));

  useEffect(() => {
    if (notesCache.has(topic.id)) {
      setMd(notesCache.get(topic.id));
      return;
    }
    let alive = true;
    setMd(undefined);
    api
      .notes(topic.id)
      .then((r) => {
        const text = r.markdown?.trim() ? stripTitle(r.markdown) : null;
        notesCache.set(topic.id, text);
        if (alive) setMd(text);
      })
      .catch(() => {
        notesCache.set(topic.id, null);
        if (alive) setMd(null);
      });
    return () => {
      alive = false;
    };
  }, [topic.id]);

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

const EMPTY_COPY: Record<WorkspaceModality, { title: string; body: string }> = {
  animation: { title: "算法演示", body: "一步步看算法怎么走：可以播放、单步、拖进度条回看，也能换成自己的输入。" },
  game: { title: "练习", body: "概念、代码追踪、手工模拟、复杂度，全部答完再看对错和解析，结果记进学习记录。" },
  codelab: { title: "编程", body: "C / C++ / Python 任选，服务端编译、按测试用例判题；编译错误按行标出来。" },
  material: { title: "讲义与习题", body: "小灯出的讲义 / 习题文件会放在这里。" },
};

export function ModalitySection({
  modality,
  artifacts,
  selectedId,
  onSelect,
  cta,
  frameHeight,
}: {
  modality: WorkspaceModality;
  artifacts: Artifact[];
  selectedId: string | null;
  onSelect: (id: string) => void;
  cta?: SectionCta | null;
  frameHeight?: string;
}) {
  const send = useChat((s) => s.send);
  const streaming = useChat((s) => !!s.streamingId);
  const status = useChat((s) => s.status);
  const ready = useChat((s) => !!s.session);
  const mine = artifacts.filter((a) => modalityOf(a) === modality);
  const active = mine.find((a) => a.id === selectedId) ?? mine.at(-1) ?? null;
  const making = !!status && !status.done && !status.failed && status.modality === modality;
  const copy = EMPTY_COPY[modality];

  return (
    <div className="flex flex-col gap-3">
      {mine.length > 1 && (
        <div role="tablist" aria-label={`本节的${MODALITY_META[modality].label}`} className="flex flex-wrap gap-1.5">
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

      {making ? (
        <section className="panel flex flex-col gap-4 px-5 py-6" aria-busy="true">
          <div className="flex items-center gap-2.5 text-[14px]">
            <span className="lamp-dots inline-flex" aria-hidden>
              <span />
              <span />
              <span />
            </span>
            <span className="font-medium">{status!.text.replace(/[…\.]+$/u, "") || `小灯正在${MODALITY_META[modality].verb}`}</span>
            {status!.title && <span className="truncate text-ink-2">· {status!.title}</span>}
          </div>
          <div className="h-[320px] rounded-md shimmer" />
        </section>
      ) : active ? (
        <ChatArtifactFrame artifact={active} height={frameHeight} />
      ) : (
        <section className="panel flex flex-col gap-2.5 px-5 py-5">
          <h2 className="m-0 text-[14px] font-bold">{copy.title}</h2>
          <p className="m-0 text-[13px] leading-[1.6] text-ink-2">{copy.body}</p>
          {cta && (
            <button type="button" className="btn btn-ink btn-sm mt-1 self-start" disabled={!ready || streaming} onClick={() => void send(cta.text)}>
              {cta.label}
            </button>
          )}
        </section>
      )}

      {active && !making && cta && (
        <div className="flex flex-wrap items-center gap-2 text-[12px] text-ink-2">
          <span>想换一组？</span>
          <button type="button" className="pill" disabled={!ready || streaming} onClick={() => void send(cta.again ?? cta.text)}>
            {cta.againLabel ?? "再来一个"}
          </button>
        </div>
      )}
    </div>
  );
}
