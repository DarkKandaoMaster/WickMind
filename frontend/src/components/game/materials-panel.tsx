"use client";

// 场景课"学习资料"面板（施工-游戏 §5 material 活动；入口是顶栏右侧的 dock 按钮）。
// 左栏：讲义 / 课件 / 习题三张卡（ready = 预生成文件，点开秒出）+ 教学视频 +"让小灯现做一份"；右栏：所选资料的预览。
// 预览 = 大纲（每节标题 + 要点）+ 下载按钮；视频 = <video controls poster>（播放时停小灯朗读）。
// 打开一份资料 = POST /api/lesson/activity {activity_id, material}（写进上课会话，后端"打开即算"完成）；
// 现做 = 同一接口带 live: true（调 create_material，讲义 / 课件分两半并行写，实测 12～17 s；等待态按 expected_seconds 画进度）。
// 文案全部来自课程包（scenes/_defaults.yaml 的 materials，按学段合并），这里只放兜底词。

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import type { Artifact, MaterialData } from "@/lib/api";
import { gameApi, type LessonVideo, type MaterialCard, type MaterialKind, type SceneActivity } from "@/lib/game";
import { stopVoice } from "@/lib/voice";
import { EntryIcon } from "./icons";
import { cn } from "@/lib/utils";
import "./materials-panel.css";

const KIND_ICON: Record<MaterialKind, string> = { handout: "book", slides: "board", exercises: "question" };
const FORMAT_WORD: Record<string, string> = { docx: "Word", pptx: "PPT" };

type Sel = { type: "file"; kind: MaterialKind } | { type: "live"; id: string } | { type: "video"; id: string } | null;

interface LiveItem {
  id: string;
  kind: MaterialKind;
  art: Artifact | null;
  started: number;
  seconds?: number;
  error?: string;
}

function sizeText(n?: number | null): string {
  if (!n) return "";
  return n >= 1024 * 1024 ? `${(n / 1024 / 1024).toFixed(1)} MB` : `${Math.max(1, Math.round(n / 1024))} KB`;
}

function durText(s?: number | null): string {
  if (!s) return "";
  const m = Math.floor(s / 60);
  return `${m}:${String(Math.round(s % 60)).padStart(2, "0")}`;
}

export function MaterialsPanel({
  activity,
  sessionId,
  textbookId,
  lessonId,
  teen,
  active,
  onOpened,
}: {
  activity: SceneActivity;
  sessionId: string | null;
  textbookId: string | null;
  lessonId: string | null;
  teen: boolean;
  /** 面板可见（不可见时暂停视频） */
  active: boolean;
  /** 出了一份资料产物（预生成或现做）：场景据此打勾 */
  onOpened: (art: Artifact) => void;
}) {
  const panel = activity.panel ?? {};
  const [availability, setAvailability] = useState<Partial<Record<MaterialKind, boolean>>>({});
  const cards = useMemo(() => (activity.materials ?? []).map((c) => ({
    ...c, ready: availability[c.kind] ?? c.ready,
  })), [activity.materials, availability]);
  const videos = useMemo(() => activity.videos ?? [], [activity.videos]);
  const make = panel.make ?? {};
  const expected = activity.expected_seconds || 18;
  const label = (k: MaterialKind) => cards.find((c) => c.kind === k)?.label || k;

  const [sel, setSel] = useState<Sel>(null);
  const [preview, setPreview] = useState<Artifact | null>(null);
  const [loading, setLoading] = useState<MaterialKind | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [lives, setLives] = useState<LiveItem[]>([]);
  const busy = lives.some((l) => !l.art && !l.error);

  const open = useCallback(
    (kind: MaterialKind) => {
      if (!sessionId || loading) return;
      setSel({ type: "file", kind });
      setError(null);
      setPreview(null);
      setLoading(kind);
      gameApi
        .activity({ session_id: sessionId, activity_id: activity.id, textbook_id: textbookId, lesson_id: lessonId, material: kind })
        .then((r) => {
          if (r.fallback?.reason === "material_unavailable") {
            setAvailability((a) => ({ ...a, [kind]: false }));
            setError(`这份资料暂时不可用，可以点「${make.label || "让小灯现做一份"}」。`);
          } else if (r.artifact) {
            setAvailability((a) => ({ ...a, [kind]: true }));
            setPreview(r.artifact);
            onOpened(r.artifact);
          } else setError("这份资料没能打开，请再试一次。");
        })
        .catch((e: Error) => setError(e.message))
        .finally(() => setLoading(null));
    },
    [sessionId, loading, activity.id, textbookId, lessonId, make.label, onOpened],
  );

  const makeLive = useCallback(
    (kind: MaterialKind) => {
      if (!sessionId || busy) return;
      stopVoice();
      const id = `live-${Date.now()}`;
      setLives((l) => [{ id, kind, art: null, started: Date.now() }, ...l]);
      setSel({ type: "live", id });
      gameApi
        .activity({ session_id: sessionId, activity_id: activity.id, textbook_id: textbookId, lesson_id: lessonId, material: kind, live: true })
        .then((r) => {
          const art = r.artifact ?? null;
          setLives((l) =>
            l.map((x) =>
              x.id === id
                ? { ...x, art, seconds: Math.round((Date.now() - x.started) / 1000), error: art ? undefined : "这次没做出来，再试一次吧" }
                : x,
            ),
          );
          if (art) onOpened(art);
        })
        .catch((e: Error) => setLives((l) => l.map((x) => (x.id === id ? { ...x, error: e.message } : x))));
    },
    [sessionId, busy, activity.id, textbookId, lessonId, onOpened],
  );

  // 首次打开自动选一份。面板常驻，重新打开时向后端确认所选预生成资料的版本。
  const inited = useRef(false);
  const wasActive = useRef(false);
  useEffect(() => {
    if (!active) {
      wasActive.current = false;
      return;
    }
    if (!sessionId || wasActive.current) return;
    wasActive.current = true;
    if (inited.current) {
      if (sel?.type === "file") open(sel.kind);
      return;
    }
    inited.current = true;
    const first = cards.find((c) => c.ready);
    if (first) open(first.kind);
    else if (videos[0]) setSel({ type: "video", id: videos[0].id });
  }, [active, sessionId, cards, videos, open, sel]);

  const clickCard = (c: MaterialCard) => (c.ready ? open(c.kind) : makeLive(c.kind));

  const live = sel?.type === "live" ? lives.find((l) => l.id === sel.id) : null;
  const video = sel?.type === "video" ? videos.find((v) => v.id === sel.id) : null;
  const fileArt = sel?.type === "file" ? preview : null;

  return (
    <div className={cn("gm", teen ? "teen" : "kid")}>
      <aside className="gm-side">
        {panel.intro && <p className="gm-intro">{panel.intro}</p>}
        <div className="gm-cards" role="list">
          {cards.map((c) => (
            <button
              key={c.kind}
              type="button"
              role="listitem"
              className={cn("gm-card", c.kind, sel?.type === "file" && sel.kind === c.kind && "on", !c.ready && "todo")}
              onClick={() => clickCard(c)}
              disabled={c.ready ? loading !== null : busy}
            >
              <span className="gm-ic">
                <EntryIcon name={KIND_ICON[c.kind]} teen={teen} />
              </span>
              <span className="gm-txt">
                <b>{c.label}</b>
                <small>{c.sub || FORMAT_WORD[c.format]}</small>
                <em>
                  {c.ready
                    ? [c.pages ? (c.format === "pptx" ? `${c.pages} 页` : `${c.pages} 节`) : c.count ? `${c.count} 题` : "", sizeText(c.size_bytes), teen ? "" : "点开就有"]
                        .filter(Boolean)
                        .join(" · ")
                    : teen
                      ? "点开现场生成"
                      : "点一下，小灯现做"}
                </em>
              </span>
              <span className={cn("gm-fmt", c.format)}>{FORMAT_WORD[c.format]}</span>
            </button>
          ))}
          {videos.map((v) => (
            <button
              key={v.id}
              type="button"
              role="listitem"
              className={cn("gm-card video", sel?.type === "video" && sel.id === v.id && "on")}
              onClick={() => setSel({ type: "video", id: v.id })}
            >
              <span className="gm-ic">
                <EntryIcon name="play" teen={teen} />
              </span>
              <span className="gm-txt">
                <b>{panel.items?.video?.label || "教学视频"}</b>
                <small>{v.title}</small>
                <em>{[panel.items?.video?.sub, durText(v.duration_s)].filter(Boolean).join(" · ")}</em>
              </span>
              <span className="gm-fmt mp4">视频</span>
            </button>
          ))}
        </div>

        <div className="gm-make">
          <div className="gm-make-h">
            <b>{make.label || "让小灯现做一份"}</b>
            {make.sub && <small>{make.sub}</small>}
          </div>
          <div className="gm-make-row">
            {cards.map((c) => (
              <button key={c.kind} type="button" className="gm-chip" disabled={busy || !sessionId} onClick={() => makeLive(c.kind)}>
                {c.label}
              </button>
            ))}
          </div>
          {lives.length > 0 && (
            <div className="gm-lives">
              {lives.map((l) => (
                <button key={l.id} type="button" className={cn("gm-live", sel?.type === "live" && sel.id === l.id && "on")} onClick={() => setSel({ type: "live", id: l.id })}>
                  <span className={cn("dot", l.art ? "ok" : l.error ? "bad" : "run")} />
                  {label(l.kind)}
                  <small>{l.art ? `现做 · ${l.seconds ?? "?"} 秒` : l.error ? "没做出来" : "正在做…"}</small>
                </button>
              ))}
            </div>
          )}
        </div>
      </aside>

      <section className="gm-main">
        {video ? (
          <VideoView video={video} active={active} />
        ) : live ? (
          live.art ? (
            <ArtView art={live.art} teen={teen} liveSeconds={live.seconds ?? 0} />
          ) : live.error ? (
            <div className="gm-empty">
              <p>{live.error}</p>
              <button type="button" className="g-btn sm" onClick={() => makeLive(live.kind)}>
                再试一次
              </button>
            </div>
          ) : (
            <Making started={live.started} expected={expected} text={make.wait || "小灯正在写"} what={label(live.kind)} teen={teen} />
          )
        ) : fileArt ? (
          <ArtView art={fileArt} teen={teen} />
        ) : sel?.type === "file" && loading === sel.kind ? (
          <div className="gm-empty">
            <span className="g-dots-load gm-dots" aria-hidden>
              <i />
              <i />
              <i />
            </span>
          </div>
        ) : (
          <div className="gm-empty">
            <p>{error || (teen ? "从左边选一份资料预览、下载。" : "点左边的卡片，看看这一课的资料吧！")}</p>
          </div>
        )}
      </section>
    </div>
  );
}

function ArtView({ art, teen, liveSeconds }: { art: Artifact; teen: boolean; liveSeconds?: number }) {
  const d = (art.data ?? {}) as MaterialData & { prebuilt?: boolean; live?: boolean };
  const word = FORMAT_WORD[d.format] ?? d.format;
  return (
    <div className="gm-art">
      <header className="gm-art-h">
        <div className="gm-badges">
          <span className={cn("gm-fmt", d.format)}>{d.format_name || word}</span>
          {d.prebuilt ? (
            <span className="gm-badge">{teen ? "预先生成 · 已审校" : "提前备好 · 点开就有"}</span>
          ) : d.live ? (
            <span className="gm-badge live">
              {teen ? "大模型现场生成" : "小灯刚刚现做的"}
              {liveSeconds != null && ` · ${teen ? "用时" : "用了"} ${liveSeconds} 秒`}
            </span>
          ) : null}
        </div>
        <h3>{art.title}</h3>
        {d.subtitle && <p>{d.subtitle}</p>}
        <div className="gm-acts">
          <a className="g-btn sm gm-dl" href={d.url} download={d.filename}>
            下载 {word}
          </a>
          <span className="gm-meta">
            {[d.pages ? (d.format === "pptx" ? `${d.pages} 页` : `${d.pages} 节`) : "", sizeText(d.size_bytes), d.filename].filter(Boolean).join(" · ")}
          </span>
        </div>
      </header>
      <ol className="gm-outline">
        {(d.sections ?? []).map((s, i) => (
          <li key={i}>
            <b>
              <span className="n">{String(i + 1).padStart(2, "0")}</span>
              {s.heading}
            </b>
            {s.bullets?.length > 0 && (
              <ul>
                {s.bullets.map((b, j) => (
                  <li key={j}>{b}</li>
                ))}
              </ul>
            )}
          </li>
        ))}
      </ol>
    </div>
  );
}

function Making({ started, expected, text, what, teen }: { started: number; expected: number; text: string; what: string; teen: boolean }) {
  const [now, setNow] = useState(Date.now());
  useEffect(() => {
    const t = window.setInterval(() => setNow(Date.now()), 500);
    return () => window.clearInterval(t);
  }, []);
  const sec = Math.max(0, (now - started) / 1000);
  // 进度：预计时间内走到 85%，之后慢慢逼近 97%
  const pct = sec < expected ? (sec / expected) * 85 : 85 + 12 * (1 - Math.exp(-(sec - expected) / expected));
  const stage = pct < 30 ? "读教材、定提纲" : pct < 75 ? "写要点和例题" : "排版成文件";
  return (
    <div className="gm-making" role="status">
      <div className="gm-pen" aria-hidden>
        <EntryIcon name="file" teen={teen} />
      </div>
      <b>
        {text}「{what}」
      </b>
      <small>
        {stage} · 已经 {Math.round(sec)} 秒（大约 {expected} 秒）
      </small>
      <div className="gm-bar">
        <i style={{ width: `${pct.toFixed(1)}%` }} />
      </div>
      <p>{teen ? "调用大模型按本课教材内容现写，写完自动排版成可下载的文件。" : "小灯正在按这一课的内容现写，写好了就能下载！"}</p>
    </div>
  );
}

function VideoView({ video, active }: { video: LessonVideo; active: boolean }) {
  const ref = useRef<HTMLVideoElement>(null);
  useEffect(() => {
    if (!active) ref.current?.pause();
  }, [active]);
  return (
    <div className="gm-video">
      <video ref={ref} key={video.id} controls preload="metadata" poster={video.poster_url ?? undefined} src={video.url} onPlay={() => stopVoice()} />
      <h3>{video.title}</h3>
      {video.summary && <p>{video.summary}</p>}
    </div>
  );
}

/** 顶栏右侧的"学习资料"按钮（场景课 dock 入口） */
export function MaterialsDock({ label, sub, onOpen, done }: { label: string; sub?: string | null; onOpen: () => void; done?: boolean }) {
  return (
    <button type="button" className={cn("gm-dock", done && "done")} onClick={onOpen} title={sub ? `${label}：${sub}` : label}>
      <span className="gm-dock-ic" aria-hidden>
        <svg viewBox="0 0 24 24">
          <path d="M3.5 6.5a2 2 0 0 1 2-2h4l2 2h7a2 2 0 0 1 2 2v9a2 2 0 0 1-2 2h-13a2 2 0 0 1-2-2z" />
          <path d="M8 13h8M8 16h5" />
        </svg>
      </span>
      <span className="gm-dock-t">
        <b>{label}</b>
        {sub && <small>{sub}</small>}
      </span>
    </button>
  );
}
