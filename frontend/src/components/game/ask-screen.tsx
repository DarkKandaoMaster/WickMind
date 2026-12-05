"use client";

// 游戏版的"问小灯"界面（K12 首页"小灯的家"、场景课、通用场景共用）：整屏大面板的打字对话。
// - 状态与发送全用 store/chat.ts（不另起一份）：界面显示的就是 chat store 当前加载的会话；
//   useAskLamp(来源) 负责"打开前把对的会话加载进 chat store"——首页 = 按学段复用的自由提问会话（lamp-guide.tsx 的 freeCallSession），
//   场景课 = 本节上课会话（scene-view.tsx 的 sessionId），通用场景 = 本课的自由会话（free-scene-view.tsx 的 ensureSession）。
//   会话一律以 quiet 模式加载（不自动开场 / 点评 / 小结）。
// - ask(text) 从小灯气泡里发出：先开界面、会话就绪后替学生发出；ask() 空着打开（输入框获得焦点）。
//   小灯正在回答别的问题时最多等 20 s，等不到就把这句话填回输入框。
// - 消息：学生（右，kid 太阳黄 / teen 琥珀）、小灯（左，带小灯头像；markdown，代码块走 shiki）→ 产物卡（演示 / 练习 / 绘本 / 讲义…，
//   点开在本界面上层的游戏面板里看，ChatArtifactFrame 接 chat store 上报学习记录；回答里新出的产物自动打开）→ 生成中的进度行
//   → 小结掌握度 → "读给我听" + 出处（默认折叠，教材出处排第一）→ 自由提问的"去上这一课" → 最新一条回复下的动作胶囊。
// - 输入：开了 voice 的学段有麦克风（识别结果填进输入框）；voice_first 学段默认"按住说话"（松开即发、回答自动朗读），可切键盘。
//   生成中发送钮换成"停"。Esc / 遮罩空白处 / 右上角叉关闭（看产物时 Esc 先关产物）。
// - 通话转写（source = "realtime"）不当气泡显示：连续的一段折成一行"语音通话 · 小灯说了 N 句"（lamp-messages.tsx 的 foldRealtime），
//   只在渲染层折叠，store 里的 messages 不动。
// - history（首页 / 地图）：头部"新对话 / 历史"，切换 = useAskLamp 的 switchTo / startNew（lamp-guide.tsx 的当前自由会话跟着换，通话也落在那里）。
// - 样式在同目录 ask-screen.css（kid / teen 两套，跟着 .g-kid / .g-teen 根）；不用方格纸组件类。

import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState, type KeyboardEvent } from "react";
import Link from "next/link";
import { api, type Artifact, type LessonHint, type LessonSummary, type Message, type SessionSummary } from "@/lib/api";
import { MODALITY_META, modalityOf, type WorkspaceModality } from "@/lib/theme";
import { TIMEOUT_SECONDS } from "@/lib/waiting";
import { lessonHref } from "@/lib/lesson";
import { useSpeech } from "@/lib/speech";
import { stopVoice } from "@/lib/voice";
import { useChat, type WaitingStatus } from "@/store/chat";
import { findLesson, useCourse } from "@/store/course";
import { useLearning } from "@/store/learning";
import { Markdown } from "@/components/chat/markdown";
import { citationLines } from "@/components/chat/citations";
import { ChatArtifactFrame, useKeptFrames } from "@/components/workspace/artifact-frame";
import { appendTranscript, useMicBlocked, useTalkMode, useVoiceInput } from "@/components/lamp/voice-input";
import { foldRealtime, type LampAction } from "@/components/lamp/lamp-messages";
import { CloseIcon, EntryIcon, HistoryIcon, KeyboardIcon, LampFigure, MicIcon, PhoneIcon, PlusIcon, SendIcon, SpeakerIcon } from "./icons";
import { newFreeCallSession, setFreeCallSession } from "./lamp-guide";
import { GameSheet } from "./sheet";
import { cn } from "@/lib/utils";
import "./ask-screen.css";

const sleep = (ms: number) => new Promise((r) => setTimeout(r, ms));

/** 把 sid 这个会话加载进 chat store（quiet）。成功返回 true */
async function ensureChatSession(sid: string, detach = false): Promise<boolean> {
  try {
    await useChat.getState().load(sid, { quiet: true, detach });
  } catch {
    return false;
  }
  return useChat.getState().session?.id === sid;
}

/** 等小灯答完当前这句（最多 maxMs），然后替学生发出 text；没发出去返回 false */
async function sendWhenIdle(sid: string, text: string, isCurrent: () => boolean): Promise<boolean> {
  const until = Date.now() + 20_000;
  while (isCurrent() && useChat.getState().streamingId && Date.now() < until) await sleep(250);
  const chat = useChat.getState();
  if (!isCurrent() || chat.session?.id !== sid || chat.streamingId) return false;
  void chat.send(text);
  return true;
}

export interface AskController {
  open: boolean;
  /** 本界面对应的会话（还没建好为 null） */
  sessionId: string | null;
  error: string | null;
  /** 没发出去的话：填回输入框（n 变了才填） */
  draft: { text: string; n: number } | null;
  /** 变了就把焦点放进输入框 */
  focusTick: number;
  /** 打开界面；带 text = 替学生发出这句话 */
  ask: (text?: string) => void;
  close: () => void;
  /** 切到另一个自由会话（只在来源是函数时有效） */
  switchTo: (sid: string) => void;
  /** 新开一个自由会话并切过去（同上） */
  startNew: () => void;
}

/** 会话来源：会话 id（场景课的上课会话，可能还在建）或"取 / 建会话"的函数（首页、通用场景） */
export function useAskLamp(source: string | null | (() => Promise<string | null>)): AskController {
  const [open, setOpen] = useState(false);
  const [lazyId, setLazyId] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [draft, setDraft] = useState<{ text: string; n: number } | null>(null);
  const [focusTick, setFocusTick] = useState(0);
  const sessionId = typeof source === "function" ? lazyId : source;
  const seq = useRef(0);

  const ask = useCallback(
    (text?: string) => {
      const my = ++seq.current;
      const t = text?.trim() || "";
      stopVoice();
      useSpeech.getState().stop();
      setOpen(true);
      setError(null);
      if (!t) setFocusTick((n) => n + 1);
      void (async () => {
        const sid = typeof source === "function" ? await source() : source;
        if (my !== seq.current) return;
        const fail = (msg: string) => {
          setError(msg);
          if (t) setDraft({ text: t, n: Date.now() });
        };
        if (!sid) return fail("小灯还没准备好，等一下再试");
        if (typeof source === "function") setLazyId(sid);
        const ready = await ensureChatSession(sid);
        if (my !== seq.current) return;
        if (!ready) return fail("小灯没连上，等一下再试");
        if (t && !(await sendWhenIdle(sid, t, () => my === seq.current)) && my === seq.current) {
          setDraft({ text: t, n: Date.now() });
        }
      })();
    },
    [source],
  );
  const close = useCallback(() => {
    seq.current++;
    setOpen(false);
    useSpeech.getState().stop();
  }, []);

  const lazy = typeof source === "function";
  const switchTo = useCallback(
    (sid: string) => {
      if (!lazy) return;
      const my = ++seq.current;
      useSpeech.getState().stop();
      setError(null);
      setFreeCallSession(sid);
      setLazyId(sid);
      void (async () => {
        if (!(await ensureChatSession(sid, true)) && my === seq.current) setError("小灯没连上，等一下再试");
      })();
    },
    [lazy],
  );
  const startNew = useCallback(() => {
    if (!lazy) return;
    const my = ++seq.current;
    // 当前会话还是空的：不再多建一个，焦点放进输入框就行
    const chat = useChat.getState();
    if (lazyId && chat.session?.id === lazyId && chat.messages.length === 0 && !chat.busySessions.includes(lazyId)) {
      setFocusTick((n) => n + 1);
      return;
    }
    useSpeech.getState().stop();
    setError(null);
    void (async () => {
      const sid = await newFreeCallSession();
      if (my !== seq.current) return;
      if (!sid) return setError("小灯还没准备好，等一下再试");
      setFreeCallSession(sid);
      setLazyId(sid);
      setFocusTick((n) => n + 1);
      if (!(await ensureChatSession(sid, true)) && my === seq.current) setError("小灯没连上，等一下再试");
    })();
  }, [lazy, lazyId]);

  return { open, sessionId, error, draft, focusTick, ask, close, switchTo, startNew };
}

/** 模态 → 游戏入口图标（icons.tsx 的 EntryIcon 名字） */
const MODALITY_ICON: Record<WorkspaceModality, string> = {
  animation: "play",
  storybook: "book",
  game: "question",
  play: "puzzle",
  codelab: "code",
  material: "file",
};

interface AskScreenProps {
  ctl: AskController;
  teen: boolean;
  /** 面板标题（缺省"问小灯"） */
  title?: string;
  /** 标题旁的小标签（本课课名） */
  tag?: string | null;
  /** 空状态里"可以这样问"的建议句（点了直接发出） */
  suggestions?: string[];
  /** 空状态小灯说的话 */
  emptyText?: string;
  actions?: LampAction[];
  /** 头部显示"新对话 / 历史"（首页、地图这类用当前自由会话的入口） */
  history?: boolean;
}

export function AskScreen({ ctl, teen, title = "问小灯", tag, suggestions, emptyText, actions, history }: AskScreenProps) {
  const { open, close, sessionId } = ctl;
  // 打开过一次才挂内容（输入区的语音状态轮询、产物 iframe 都不在首屏起来）；之后关上只是隐藏，产物进度保留
  const [mounted, setMounted] = useState(false);
  useEffect(() => {
    if (open) setMounted(true);
  }, [open]);

  const session = useChat((s) => s.session);
  const ready = !!sessionId && session?.id === sessionId;
  const messages = useChat((s) => (ready ? s.messages : EMPTY));
  const streamingId = useChat((s) => (ready ? s.streamingId : null));
  const busySessions = useChat((s) => s.busySessions);
  const status = useChat((s) => (ready ? s.status : null));
  const chatError = useChat((s) => (ready ? s.error : null));
  const artifacts = useChat((s) => (ready ? s.artifacts : EMPTY_ART));
  const send = useChat((s) => s.send);
  const stop = useChat((s) => s.stop);
  const chatProfile = useChat((s) => s.profile);
  const learningProfile = useLearning((s) => s.profile);
  const profile = (ready ? chatProfile : null) ?? learningProfile;
  const voiceOn = !!profile?.modalities.includes("voice");
  const speaking = useSpeech((s) => !!s.speakingId && !s.loading);
  const wide = useWide();

  // ---------------- 产物：点卡片在上层游戏面板里看；本界面开着时回答里新出的产物自动打开
  const [artId, setArtId] = useState<string | null>(null);
  const seen = useRef<Set<string> | null>(null);
  useEffect(() => {
    seen.current = null;
    setArtId(null);
  }, [sessionId]);
  useEffect(() => {
    if (!ready) return;
    if (!seen.current) {
      seen.current = new Set(artifacts.map((a) => a.id));
      return;
    }
    const fresh = artifacts.filter((a) => !seen.current!.has(a.id));
    if (!fresh.length) return;
    fresh.forEach((a) => seen.current!.add(a.id));
    // 通话里小灯放过的演示（meta.call）挂断后 reload 进来：学生在通话里已经看过，不自动弹出
    const pop = fresh.filter((a) => !a.meta?.call);
    if (open && pop.length) setArtId(pop.at(-1)!.id);
    // sessionId：换会话时与上面的重置同一轮跑，先按新会话的产物建好 seen（旧产物不自动打开）
  }, [artifacts, ready, open, sessionId]);
  const art = artifacts.find((a) => a.id === artId) ?? null;
  const artOpen = open && !!art;
  const artIds = useMemo(() => artifacts.map((a) => a.id), [artifacts]);
  const kept = useKeptFrames(artOpen ? art.id : null, artIds);

  // ---------------- 历史对话：盖在消息区上的列表层，每次打开重新拉
  const [hist, setHist] = useState<{ items: SessionSummary[] | null; error: string | null } | null>(null);
  const histSeq = useRef(0);
  const openHistory = useCallback(() => {
    const my = ++histSeq.current;
    setHist({ items: null, error: null });
    const { packId, profileId } = useLearning.getState();
    api
      .listSessions({ kind: "free", pack_id: packId, profile_id: profileId, limit: 30 })
      .then((r) => my === histSeq.current && setHist((h) => h && { items: r.items, error: null }))
      .catch(() => my === histSeq.current && setHist((h) => h && { items: [], error: "没取到历史对话，等一下再试" }));
  }, []);
  const closeHistory = useCallback(() => {
    histSeq.current++;
    setHist(null);
  }, []);
  useEffect(() => {
    if (!open) closeHistory();
  }, [open, closeHistory]);

  // Esc：看产物时由产物面板自己关；历史列表开着先关列表；否则关本界面
  useEffect(() => {
    if (!open || artOpen) return;
    const onKey = (e: globalThis.KeyboardEvent) => {
      if (e.key !== "Escape") return;
      if (hist) closeHistory();
      else close();
    };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [open, artOpen, close, hist, closeHistory]);

  // ---------------- 重试：停掉当前这轮，再发一次学生最后一句
  const lastUser = [...messages].reverse().find((m) => m.role === "user" && m.source !== "realtime")?.content ?? null;
  const retry = useCallback(() => {
    if (!lastUser) return;
    stop();
    const t0 = Date.now();
    const tick = () => {
      const chat = useChat.getState();
      if (chat.session?.id !== sessionId) return;
      if (!chat.streamingId || Date.now() - t0 > 1500) void chat.send(lastUser);
      else setTimeout(tick, 30);
    };
    setTimeout(tick, 30);
  }, [lastUser, sessionId, stop]);

  // ---------------- 滚到底
  const scrollRef = useRef<HTMLDivElement>(null);
  const last = messages.at(-1);
  const tail = [messages.length, last?.content.length ?? 0, last?.artifacts?.length ?? 0, last?.citations?.length ?? 0, !!streamingId, status?.done, open].join("|");
  useEffect(() => {
    const box = scrollRef.current;
    if (box) box.scrollTop = box.scrollHeight;
  }, [tail]);

  if (!mounted) return null;

  const lastAssistantId = [...messages].reverse().find((m) => m.role === "assistant")?.id;
  const userAsked = messages.some((m) => m.role === "user");
  const mood = streamingId ? "think" : speaking ? "talk" : "idle";
  const moodText = streamingId ? (teen ? "正在思考…" : "小灯正在想…") : speaking ? (teen ? "正在朗读" : "小灯在读给你听") : teen ? "有问题直接问" : "有不懂的，随便问我！";
  const busyErr = ctl.error ?? (chatError ? "出错了，再试一次吧" : null);
  const items = foldRealtime(messages);

  return (
    <>
      <div className="g-mask g-ak-mask" hidden={!open} onClick={(e) => e.target === e.currentTarget && close()}>
        <div role="dialog" aria-modal="true" aria-label={title} className={cn("g-ak", teen ? "teen" : "kid")}>
          <header className="g-ak-head">
            <span className={cn("g-ak-fig", mood)} aria-hidden>
              <LampFigure />
            </span>
            <div className="g-ak-titles">
              <h2>
                {title}
                {tag && <span className="g-ak-tag">{tag}</span>}
              </h2>
              <p className="g-ak-mood" role="status">
                {moodText}
              </p>
            </div>
            {history && (
              <div className="g-ak-headbtns">
                <button
                  type="button"
                  className="g-ak-hbtn"
                  onClick={() => {
                    closeHistory();
                    ctl.startNew();
                  }}
                  aria-label="新对话"
                  title="新对话"
                >
                  <PlusIcon />
                  <span>新对话</span>
                </button>
                <button
                  type="button"
                  className={cn("g-ak-hbtn", hist && "on")}
                  onClick={() => (hist ? closeHistory() : openHistory())}
                  aria-expanded={!!hist}
                  aria-label="历史对话"
                  title="历史对话"
                >
                  <HistoryIcon />
                  <span>历史</span>
                </button>
              </div>
            )}
            <button type="button" className="g-close g-ak-close" onClick={close} aria-label="关闭" title="关闭">
              <CloseIcon />
            </button>
          </header>

          <div className="g-ak-body">
            <div ref={scrollRef} className="g-ak-scroll">
              {!ready ? (
                ctl.error ? (
                  <p className="g-ak-empty">{ctl.error}</p>
                ) : (
                  <div className="g-ak-wait" role="status">
                    <Dots />
                    {teen ? "正在连接…" : "小灯马上就来…"}
                  </div>
                )
              ) : (
                <>
                  {!userAsked && (
                    <div className="g-ak-hello">
                      <LampRow>
                        <div className="g-ak-bub lamp">{emptyText ?? (teen ? "有什么不懂的，直接问我。" : "嗨！有什么不懂的，打字或者说给我听吧！")}</div>
                      </LampRow>
                      {!!suggestions?.length && (
                        <div className="g-ak-suggest">
                          <span>可以这样问：</span>
                          {suggestions.map((s) => (
                            <button key={s} type="button" disabled={!!streamingId} onClick={() => void send(s)}>
                              {s}
                            </button>
                          ))}
                        </div>
                      )}
                    </div>
                  )}
                  <div className="g-ak-list">
                    {items.map((it) =>
                      it.kind === "call" ? (
                        <CallRow
                          key={it.id}
                          said={it.said}
                          artifacts={it.artifacts}
                          onOpenArtifact={(a) => setArtId(a.id)}
                          actions={!!actions?.length && !streamingId && !!lastAssistantId && it.ids.includes(lastAssistantId) ? actions : undefined}
                          onAction={(t) => void send(t)}
                        />
                      ) : (
                        <MessageRow
                          key={it.m.id}
                          m={it.m}
                          streaming={it.m.id === streamingId}
                          status={status?.messageId === it.m.id ? status : null}
                          voice={voiceOn}
                          profileId={profile?.id ?? null}
                          actions={!!actions?.length && !streamingId && it.m.id === lastAssistantId && !!it.m.content ? actions : undefined}
                          onAction={(t) => void send(t)}
                          onOpenArtifact={(a) => setArtId(a.id)}
                          onRetry={retry}
                          onLeave={close}
                        />
                      ),
                    )}
                  </div>
                </>
              )}
            </div>
            {history && hist && (
              <HistoryLayer
                items={hist.items}
                error={hist.error}
                current={sessionId}
                busySessions={busySessions}
                onPick={(sid) => {
                  closeHistory();
                  ctl.switchTo(sid);
                }}
                onClose={closeHistory}
              />
            )}
          </div>

          {busyErr && ready && (
            <div className="g-ak-err" role="alert">
              <span>{busyErr}</span>
              {chatError && lastUser && !streamingId && (
                <button type="button" onClick={retry}>
                  再试一次
                </button>
              )}
            </div>
          )}

          {open && (
            <GameComposer
              key={sessionId ?? "none"}
              teen={teen}
              disabled={!ready}
              streaming={!!streamingId}
              voice={voiceOn}
              voiceFirst={!!profile?.voice_first}
              profileId={profile?.id ?? null}
              sessionId={sessionId}
              placeholder={(wide && profile?.composer_hint) || (teen ? "输入你的问题…" : "打字问小灯…")}
              draft={ctl.draft}
              focusTick={ctl.focusTick}
              onSend={(t, o) => void send(t, o)}
              onStop={stop}
            />
          )}
        </div>
      </div>

      {/* 看产物：游戏面板盖在对话上面；看过的 iframe 不卸载（hidden 切换），做到一半的题、播放位置都在 */}
      <GameSheet open={artOpen} onClose={() => setArtId(null)} title={art?.title} tag={art ? MODALITY_META[modalityOf(art)].label : undefined} tall label={art?.title}>
        {artifacts
          .filter((a) => kept.has(a.id))
          .map((a) => {
            const visible = artOpen && a.id === art?.id;
            return (
              <div key={a.id} className="g-frame" hidden={!visible}>
                <ChatArtifactFrame artifact={a} headless active={visible} height="100%" className="h-full" />
              </div>
            );
          })}
      </GameSheet>
    </>
  );
}

/** 宽屏（> 760）才用课程包的长提示语，手机上换短的 */
function useWide(): boolean {
  const [wide, setWide] = useState(true);
  useEffect(() => {
    const mq = window.matchMedia("(min-width: 761px)");
    const f = () => setWide(mq.matches);
    f();
    mq.addEventListener("change", f);
    return () => mq.removeEventListener("change", f);
  }, []);
  return wide;
}

const EMPTY: Message[] = [];
const EMPTY_ART: Artifact[] = [];

function LampRow({ children }: { children: React.ReactNode }) {
  return (
    <div className="g-ak-row lamp">
      <span className="g-ak-av" aria-hidden>
        <LampFigure />
      </span>
      <div className="g-ak-col">{children}</div>
    </div>
  );
}

/** 入口图标两套都画上，由 .g-ak.kid / .teen 决定显示哪一套（免得一路传 teen） */
function GIcon({ name, className }: { name: string; className?: string }) {
  return (
    <>
      <EntryIcon name={name} className={cn(className, "kid-ic")} />
      <EntryIcon name={name} teen className={cn(className, "teen-ic")} />
    </>
  );
}

function Dots() {
  return (
    <span className="g-ak-dots" aria-hidden>
      <i />
      <i />
      <i />
    </span>
  );
}

function MessageRow({
  m,
  streaming,
  status,
  voice,
  profileId,
  actions,
  onAction,
  onOpenArtifact,
  onRetry,
  onLeave,
}: {
  m: Message;
  streaming: boolean;
  status: WaitingStatus | null;
  voice: boolean;
  profileId: string | null;
  actions?: LampAction[];
  onAction: (text: string) => void;
  onOpenArtifact: (a: Artifact) => void;
  onRetry: () => void;
  onLeave: () => void;
}) {
  if (m.role === "note") return <div className="g-ak-note">{m.content}</div>;
  if (m.role === "user") {
    return (
      <div className="g-ak-row me">
        <div className="g-ak-bub me">
          {m.voice && (
            <span className="g-ak-via" title="语音提问">
              <MicIcon />
            </span>
          )}
          {m.content}
        </div>
      </div>
    );
  }
  const hasTools = !streaming && ((voice && !!m.content) || !!m.citations?.length);
  return (
    <LampRow>
      {m.content ? (
        <div className="g-ak-bub lamp">
          <div className="prose-chat g-ak-md">
            <Markdown content={m.content} />
          </div>
        </div>
      ) : streaming && !status ? (
        <div className="g-ak-bub lamp thinking" aria-label="小灯正在想">
          <Dots />
        </div>
      ) : null}
      {m.artifacts?.map((a) => (
        <ArtifactCard key={a.id} a={a} onOpen={() => onOpenArtifact(a)} />
      ))}
      {status && <StatusLine status={status} onRetry={onRetry} />}
      {m.summary && <SummaryLine summary={m.summary} />}
      {!streaming && m.lessonHint && <HintCard hint={m.lessonHint} onLeave={onLeave} />}
      {hasTools && (
        <Tools id={m.id} text={voice ? m.content : ""} profileId={profileId} lines={citationLines(m.citations ?? [])} />
      )}
      {actions && (
        <div className="g-ak-chips">
          {actions.map((a) => (
            <button key={a.label} type="button" onClick={() => onAction(a.text ?? a.label)}>
              {a.label}
            </button>
          ))}
        </div>
      )}
    </LampRow>
  );
}

/** 一段通话：只留一行居中的记录，不显示转写文字 */
function CallRow({ said, artifacts, onOpenArtifact, actions, onAction }: {
  said: number;
  /** 通话里小灯放过的演示：照普通产物卡列在这一行下面 */
  artifacts: Artifact[];
  onOpenArtifact: (a: Artifact) => void;
  actions?: LampAction[];
  onAction: (text: string) => void;
}) {
  return (
    <>
      <div className="g-ak-call">
        <PhoneIcon />
        <span>{said > 0 ? `语音通话 · 小灯说了 ${said} 句` : "语音通话"}</span>
      </div>
      {artifacts.length > 0 && (
        <LampRow>
          {artifacts.map((a) => (
            <ArtifactCard key={a.id} a={a} onOpen={() => onOpenArtifact(a)} />
          ))}
        </LampRow>
      )}
      {actions && (
        <div className="g-ak-chips g-ak-call-chips">
          {actions.map((a) => (
            <button key={a.label} type="button" onClick={() => onAction(a.text ?? a.label)}>
              {a.label}
            </button>
          ))}
        </div>
      )}
    </>
  );
}

/** 今天 HH:mm，否则 M-D */
function shortTime(iso: string): string {
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return "";
  const now = new Date();
  const today = d.getFullYear() === now.getFullYear() && d.getMonth() === now.getMonth() && d.getDate() === now.getDate();
  return today ? `${String(d.getHours()).padStart(2, "0")}:${String(d.getMinutes()).padStart(2, "0")}` : `${d.getMonth() + 1}-${d.getDate()}`;
}

function HistoryLayer({
  items,
  error,
  current,
  busySessions,
  onPick,
  onClose,
}: {
  items: SessionSummary[] | null;
  error: string | null;
  current: string | null;
  busySessions: string[];
  onPick: (sid: string) => void;
  onClose: () => void;
}) {
  const missing = items
    ? busySessions.filter((id) => id !== current && !items.some((s) => s.id === id))
    : [];
  const rows = [
    ...missing.map((id) => ({ id, title: "生成中的对话", updated_at: "" })),
    ...(items ?? []),
  ];
  return (
    <div className="g-ak-hist" role="region" aria-label="历史对话">
      <div className="g-ak-hist-head">
        <b>历史对话</b>
        <button type="button" onClick={onClose}>
          收起
        </button>
      </div>
      <div className="g-ak-hist-list">
        {items === null ? (
          <div className="g-ak-wait" role="status">
            <Dots />
          </div>
        ) : error ? (
          <p className="g-ak-hist-empty">{error}</p>
        ) : rows.length === 0 ? (
          <p className="g-ak-hist-empty">还没有聊过的对话。</p>
        ) : (
          rows.map((s) => (
            <button
              key={s.id}
              type="button"
              className={cn("g-ak-hist-item", s.id === current && "on")}
              aria-current={s.id === current ? "true" : undefined}
              onClick={() => onPick(s.id)}
            >
              <span className="t">{s.title?.trim() || "新对话"}</span>
              {busySessions.includes(s.id) && <span className="g-ak-hist-busy">生成中</span>}
              {s.updated_at && <span className="d">{shortTime(s.updated_at)}</span>}
            </button>
          ))
        )}
      </div>
    </div>
  );
}

function ArtifactCard({ a, onOpen }: { a: Artifact; onOpen: () => void }) {
  const mod = modalityOf(a);
  return (
    <button type="button" className={cn("g-ak-art", `m-${mod}`)} onClick={onOpen}>
      <span className="ic">
        <GIcon name={MODALITY_ICON[mod]} />
      </span>
      <span className="txt">
        <small>{MODALITY_META[mod].label}</small>
        <b>{a.title}</b>
      </span>
      <span className="go">打开</span>
    </button>
  );
}

/** 生成器工作中：跳动的三个点 + 文案 + 约 n s；做好了一句话；失败 / 超时给"再试一次" */
function StatusLine({ status, onRetry }: { status: WaitingStatus; onRetry: () => void }) {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    if (status.done) return;
    const t = window.setInterval(() => setNow(Date.now()), 1000);
    return () => window.clearInterval(t);
  }, [status.done]);
  const elapsed = Math.max(0, Math.round((now - status.startedAt) / 1000));
  if (status.failed || (!status.done && elapsed >= TIMEOUT_SECONDS)) {
    return (
      <div className="g-ak-status bad">
        <span>{status.failed ? "这次没做出来。" : `等了 ${TIMEOUT_SECONDS} 秒还没好。`}</span>
        <button type="button" onClick={onRetry}>
          再试一次
        </button>
      </div>
    );
  }
  if (status.done) return <div className="g-ak-status ok">做好啦！点上面的卡片就能打开。</div>;
  const label = status.text.replace(/[…\.]+$/u, "");
  const stage = status.stageIndex >= 0 ? status.stages[status.stageIndex] : null;
  const pct = status.expected ? Math.min(95, Math.round((elapsed / status.expected) * 100)) : null;
  return (
    <div className="g-ak-status" role="status">
      <Dots />
      <span className="t">
        {label}
        {stage ? ` · ${stage}` : ""}
      </span>
      <span className="s">{status.expected ? `约 ${status.expected} 秒 · ${elapsed}` : elapsed} 秒</span>
      {pct !== null && (
        <span className="bar" aria-hidden>
          <i style={{ width: `${pct}%` }} />
        </span>
      )}
    </div>
  );
}

function SummaryLine({ summary }: { summary: LessonSummary }) {
  const p = (v: number) => `${Math.round(Math.max(0, Math.min(1, v)) * 100)}%`;
  return (
    <div className="g-ak-sum">
      <span>本课掌握度</span>
      <b>
        {p(summary.before)} → {p(summary.after)}
      </b>
      {summary.total > 0 && (
        <small>
          练习 {summary.correct} / {summary.total}
        </small>
      )}
      {summary.mastered && <em>已掌握</em>}
    </div>
  );
}

/** 自由提问的回答末尾："这个问题在 x 这一课里讲过 · 去上这一课" */
function HintCard({ hint, onLeave }: { hint: LessonHint; onLeave: () => void }) {
  const textbook = useCourse((s) => s.textbook);
  const hit = findLesson(textbook, { topicId: hint.topic.id });
  return (
    <Link className="g-ak-hint" href={lessonHref(hint.topic.id, { lessonId: hit?.lesson.id ?? null })} onClick={onLeave}>
      <GIcon name="map" className="ic" />
      <span>
        <small>这一课里讲过</small>
        <b>{hit ? `${hit.lesson.number} ${hit.lesson.title}`.trim() : hint.topic.title}</b>
      </span>
      <em>去闯关 ›</em>
    </Link>
  );
}

/** "读给我听" + 出处（折叠） */
function Tools({ id, text, profileId, lines }: { id: string; text: string; profileId: string | null; lines: ReturnType<typeof citationLines> }) {
  const [openCite, setOpenCite] = useState(false);
  return (
    <div className="g-ak-tools">
      <div className="row">
        {text && <SpeakButton id={id} text={text} profileId={profileId} />}
        {lines.length > 0 && (
          <button type="button" className="g-ak-tool" aria-expanded={openCite} onClick={() => setOpenCite((v) => !v)}>
            <GIcon name="book" className="ic" />
            出处 {lines.length}
            <span className={cn("caret", openCite && "on")} aria-hidden>
              ›
            </span>
          </button>
        )}
      </div>
      {openCite && (
        <ul className="g-ak-cites">
          {lines.map((l) => (
            <li key={l.label} className={cn(l.book && "book")} title={l.snippet ? `“${l.snippet}”` : undefined}>
              {l.label}
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

function SpeakButton({ id, text, profileId }: { id: string; text: string; profileId: string | null }) {
  const active = useSpeech((s) => s.speakingId === id);
  const loading = useSpeech((s) => s.loading);
  const speak = useSpeech((s) => s.speak);
  const stopSpeak = useSpeech((s) => s.stop);
  if (!active) {
    return (
      <button type="button" className="g-ak-tool" onClick={() => void speak(id, text, profileId)}>
        <SpeakerIcon className="ic" />
        读给我听
      </button>
    );
  }
  return (
    <button type="button" className="g-ak-tool on" onClick={stopSpeak} aria-label="停止朗读">
      <span className="wave" aria-hidden>
        <i />
        <i />
        <i />
        <i />
      </span>
      {loading ? "准备声音…" : "正在读 · 点我停"}
    </button>
  );
}

/**
 * 输入区：一行可长高的输入框（Enter 发送，Shift+Enter 换行，输入法组合中不发）+ 麦克风 + 发送（生成中换成"停"）。
 * voice_first 学段默认"按住说话"大按钮（松开即发，回答自动朗读），左边小键盘钮切回打字；选择按学段记在本机（useTalkMode）。
 */
function GameComposer({
  teen,
  disabled,
  streaming,
  voice,
  voiceFirst,
  profileId,
  sessionId,
  placeholder,
  draft,
  focusTick,
  onSend,
  onStop,
}: {
  teen: boolean;
  disabled: boolean;
  streaming: boolean;
  voice: boolean;
  voiceFirst: boolean;
  profileId: string | null;
  sessionId: string | null;
  placeholder: string;
  draft: { text: string; n: number } | null;
  focusTick: number;
  onSend: (text: string, opts?: { voice?: boolean }) => void;
  onStop: () => void;
}) {
  const [text, setText] = useState("");
  const ref = useRef<HTMLTextAreaElement>(null);
  const blocked = useMicBlocked();
  const [talkMode, setTalkMode] = useTalkMode(profileId, voiceFirst);
  const holdMode = voice && voiceFirst && talkMode && !blocked;
  // 从气泡里带过来、没发出去的话：填回输入框
  const draftN = useRef<number | null>(null);
  useEffect(() => {
    if (!draft || draft.n === draftN.current) return;
    draftN.current = draft.n;
    setText(draft.text);
    setTalkMode(false);
    // 只在这条草稿变化时填一次
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [draft]);
  // 空着打开：焦点放进输入框（按住说话模式不抢焦点）
  useEffect(() => {
    if (!focusTick || holdMode) return;
    const t = window.setTimeout(() => ref.current?.focus(), 60);
    return () => window.clearTimeout(t);
  }, [focusTick, holdMode]);
  // 输入框随内容长高（最多约 4 行）
  const caretToEnd = useRef(false);
  useLayoutEffect(() => {
    const el = ref.current;
    if (!el) return;
    // 空着时按 CSS 的最小高度（长提示语不把输入框撑高）
    el.style.height = "auto";
    if (el.value) el.style.height = `${Math.min(el.scrollHeight, 132)}px`;
    if (caretToEnd.current) {
      caretToEnd.current = false;
      el.focus();
      el.setSelectionRange(el.value.length, el.value.length);
    }
  }, [text, holdMode]);

  const v = useVoiceInput({
    sessionId,
    disabled,
    streaming,
    direct: holdMode,
    blocked: voice ? blocked : "没有开语音",
    onTranscript: (t) => {
      caretToEnd.current = true;
      setText((prev) => appendTranscript(prev, t));
    },
    onSendVoice: (t) => onSend(t, { voice: true }),
  });

  const hasText = !!text.trim();
  const submit = () => {
    const t = text.trim();
    if (!t || disabled || streaming) return;
    onSend(t);
    setText("");
  };
  const onKeyDown = (e: KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing && e.keyCode !== 229) {
      e.preventDefault();
      submit();
    }
  };
  const stopBtn = (
    <button type="button" className="g-ak-round stop" onClick={onStop} aria-label="停止" title="停止">
      <span className="sq" aria-hidden />
    </button>
  );
  const hint = voice ? v.hint : null;
  const rec = v.live;

  if (holdMode) {
    const label = v.holding
      ? `松开发送 ${v.state === "recording" ? v.clock : "0:00"}`
      : v.state === "recording"
        ? `点一下停止 ${v.clock}`
        : v.state === "starting"
          ? "正在打开麦克风…"
          : v.state === "transcribing"
            ? "正在听懂你的话…"
            : teen
              ? "按住说话"
              : "按住说话，松开就发";
    return (
      <div className="g-ak-compose">
        {hint && <div className={cn("g-ak-hint-line", v.error && "bad")}>{hint}</div>}
        <div className="g-ak-inrow">
          <button
            type="button"
            className="g-ak-round alt"
            aria-label="改用打字"
            title="改用打字"
            onClick={() => {
              v.cancel();
              setTalkMode(false);
            }}
          >
            <KeyboardIcon />
          </button>
          <button type="button" {...v.handlers} className={cn("g-ak-hold", rec && "rec")}>
            <MicIcon />
            <span>{label}</span>
          </button>
          {streaming && stopBtn}
        </div>
      </div>
    );
  }

  return (
    <div className="g-ak-compose">
      {hint && <div className={cn("g-ak-hint-line", v.error && "bad")}>{hint}</div>}
      <div className="g-ak-inrow">
        <div className="g-ak-field">
          <textarea
            ref={ref}
            rows={1}
            value={text}
            onChange={(e) => setText(e.target.value)}
            onKeyDown={onKeyDown}
            placeholder={v.state === "transcribing" ? "正在听懂你的话…" : placeholder}
            disabled={disabled}
            aria-label="打字问小灯"
            enterKeyHint="send"
          />
        </div>
        {voice &&
          (voiceFirst && !blocked ? (
            <button type="button" className="g-ak-round alt" aria-label="改用按住说话" title="改用按住说话" onClick={() => setTalkMode(true)}>
              <MicIcon />
            </button>
          ) : (
            <span title={blocked ?? undefined} className="g-ak-micwrap">
              <button type="button" {...v.handlers} className={cn("g-ak-round mic", rec && "rec", v.state === "transcribing" && "busy")}>
                <MicIcon />
                {v.holding && <span className="clk">{v.state === "recording" ? v.clock : "0:00"}</span>}
              </button>
            </span>
          ))}
        {streaming ? (
          stopBtn
        ) : (
          <button type="button" className={cn("g-ak-round send", hasText && !disabled && "on")} onClick={submit} disabled={!hasText || disabled} aria-label="发送" title="发送">
            <SendIcon />
          </button>
        )}
      </div>
    </div>
  );
}
