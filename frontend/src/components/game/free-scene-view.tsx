"use client";

// /course/free?tb=&lesson=（K12，profile.scene_style 有值）：教材里"暂未收录"的课（lesson.mapped = false，没有知识点）的通用场景页。
// 场景接口 GET /api/pack/{pack}/textbooks/{tb}/lessons/{lesson}/scene 对这种课给 default: true、activities: []、
// 开场白 = 课程包 scenes/_defaults.yaml 的 unmapped_intro（课名已代入）。页面：整屏通用场景插画 + 小灯说开场白，
// 画里两处字（坐标与文案都来自 _defaults.yaml，接口字段 title_entry / ask_entry）：告示牌 / 玻璃板上写"课号 课名"+ 一行小字（只展示），
// 黑板 / 平板上是"问问小灯"入口（点开 = 面板里的问小灯对话，课名做成建议的第一句话）；另有"按住问小灯"实时通话。
// 接口没给 ask_entry（或接口不通）时，"问问小灯"挪到小灯字幕气泡里的按钮。
// HUD：返回闯关地图（本单元）+ 课名彩带；不计星星。
// 会话：自由提问会话 POST /api/sessions {textbook_id, lesson_id}（不带 topic），第一次点气泡 / 通话时才建，同一课在本页生命周期内复用。
// 课其实已收录（地址被手改 / 教材更新）→ 直接换到它的场景课。接口不通 → 通用风景 + 前端拼一句开场白。

import { useCallback, useEffect, useMemo, useRef, useState, type CSSProperties } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { api, type Textbook } from "@/lib/api";
import { LampPanel } from "@/components/lamp/lamp-panel";
import { gameApi, normalizeScene, type Scene, type SceneEntry, type SceneStyle } from "@/lib/game";
import { lessonHref } from "@/lib/lesson";
import { say, stopVoice } from "@/lib/voice";
import { useChat } from "@/store/chat";
import { findLesson, useCourse } from "@/store/course";
import { useLearning } from "@/store/learning";
import { GameRoot, Stage } from "./stage";
import { Hud, Ribbon, RoundButton } from "./hud";
import { BackIcon } from "./icons";
import { Entry } from "./entry";
import { CallSheet, LampGuide, useLampCall } from "./lamp-guide";
import { GameSheet } from "./sheet";
import { cn } from "@/lib/utils";

/** 每课一个自由会话（本页生命周期内复用，免得每点一次建一个） */
const freeSessions = new Map<string, string>();

/** 场景接口的 title_entry / ask_entry（暂未收录的课才有；SceneEntry 形状） */
function entryOf(v: unknown): SceneEntry | null {
  if (!v || typeof v !== "object") return null;
  const e = v as Record<string, unknown>;
  if (typeof e.x !== "number" || typeof e.y !== "number") return null;
  const obj = e.type === "object" && typeof e.w === "number" && typeof e.h === "number";
  return {
    type: obj ? "object" : "bubble",
    x: e.x,
    y: e.y,
    w: obj ? (e.w as number) : undefined,
    h: obj ? (e.h as number) : undefined,
    skin: typeof e.skin === "string" ? e.skin : undefined,
    icon: typeof e.icon === "string" ? e.icon : "question",
    label: typeof e.label === "string" ? e.label : "",
    sub: typeof e.sub === "string" ? e.sub : null,
  };
}

interface RawLesson {
  number?: string;
  title?: string;
  mapped?: boolean;
  topics?: { id: string; title: string }[];
  unit?: { id: string; number?: string; title?: string } | null;
}

export function FreeLessonView({ gameStyle }: { gameStyle: SceneStyle }) {
  const router = useRouter();
  const narrow = useNarrow();
  const search = useSearchParams();
  const teen = gameStyle === "teen";
  const packId = useLearning((s) => s.packId);
  const profileId = useLearning((s) => s.profileId);
  const currentTbId = useLearning((s) => s.textbookId);
  const tbId = search.get("tb") ?? currentTbId;
  const lessonId = search.get("lesson");

  // 教材（课名 / 单元兜底用）
  const currentTextbook = useCourse((s) => s.textbook);
  const loadTextbook = useCourse((s) => s.loadTextbook);
  useEffect(() => {
    void loadTextbook();
  }, [loadTextbook]);
  const [extraTb, setExtraTb] = useState<Textbook | null>(null);
  const otherTb = tbId && tbId !== currentTbId ? tbId : null;
  useEffect(() => {
    if (!otherTb || !packId) return;
    let alive = true;
    api
      .textbook(packId, otherTb)
      .then((t) => alive && setExtraTb(t))
      .catch(() => undefined);
    return () => {
      alive = false;
    };
  }, [otherTb, packId]);
  const textbook = otherTb ? extraTb : currentTextbook;
  const place = useMemo(() => findLesson(textbook, { lessonId }), [textbook, lessonId]);

  // 场景
  const [scene, setScene] = useState<{ scene: Scene; lesson: RawLesson | null; title: SceneEntry | null; ask: SceneEntry | null } | null>(null);
  const [failed, setFailed] = useState(false);
  useEffect(() => {
    if (!packId || !tbId || !lessonId) return;
    let alive = true;
    gameApi
      .scene(packId, tbId, lessonId, profileId)
      .then((raw) => {
        if (!alive) return;
        setScene({ scene: normalizeScene(raw, gameStyle), lesson: (raw.lesson as RawLesson) ?? null, title: entryOf(raw.title_entry), ask: entryOf(raw.ask_entry) });
      })
      .catch(() => alive && setFailed(true));
    return () => {
      alive = false;
    };
  }, [packId, tbId, lessonId, profileId, gameStyle]);

  const lesson = scene?.lesson;
  const number = lesson?.number ?? place?.lesson.number ?? "";
  const lessonTitle = lesson?.title ?? place?.lesson.title ?? "";
  const unit = lesson?.unit ?? (place ? { id: place.unit.id, number: place.unit.number, title: place.unit.title } : null);
  const title = scene?.scene.title || `${number} ${lessonTitle}`.trim() || "自由提问";
  const sub = unit ? [unit.number, unit.title].filter(Boolean).join(" · ") : null;
  const mapHref = unit?.id ? `/course?unit=${encodeURIComponent(unit.id)}` : "/course";

  // 课其实已收录：换到它的场景课
  useEffect(() => {
    const t = lesson?.topics?.[0] ?? place?.lesson.topics[0];
    const mapped = lesson ? lesson.mapped !== false && !!lesson.topics?.length : !!place?.lesson.topics.length;
    if (mapped && t && lessonId) router.replace(lessonHref(t.id, { textbookId: tbId, lessonId }));
  }, [lesson, place, lessonId, tbId, router]);

  // 小灯开场白
  const [caption, setCaption] = useState<string | null>(null);
  const spoke = useRef(false);
  const sceneIntro = scene?.scene.intro ?? null;
  const intro = useMemo(
    () => sceneIntro ?? (failed && lessonTitle ? { text: `「${lessonTitle}」这一课还在准备。有想问的，就问问我吧！`, voice_url: null } : null),
    [sceneIntro, failed, lessonTitle],
  );
  useEffect(() => {
    if (spoke.current || !intro) return;
    spoke.current = true;
    setCaption(intro.text);
    void say(intro.text, { voiceUrl: intro.voice_url, profileId });
  }, [intro, profileId]);
  useEffect(() => () => stopVoice(), []);

  // 自由会话（懒建）
  const [sessionId, setSessionId] = useState<string | null>(null);
  const ensureSession = useCallback(async (): Promise<string | null> => {
    if (!lessonId) return null;
    const key = `${packId}/${profileId}/${tbId}/${lessonId}`;
    let id = freeSessions.get(key) ?? null;
    if (!id) {
      try {
        const s = await api.createSession({ pack_id: packId, profile_id: profileId, textbook_id: tbId, lesson_id: lessonId });
        id = s.id;
        freeSessions.set(key, id);
      } catch {
        return null;
      }
    }
    if (useChat.getState().session?.id !== id) await useChat.getState().load(id, { quiet: true });
    setSessionId(id);
    return id;
  }, [packId, profileId, tbId, lessonId]);

  const { call, start, close, blocked } = useLampCall(ensureSession);
  const ask = () => void start().then((err) => err && setCaption(scene?.scene.why_hint ? `${scene.scene.why_hint.text}（${err}）` : err));

  const [chatOpen, setChatOpen] = useState(false);
  const [chatError, setChatError] = useState<string | null>(null);
  const openChat = () => {
    stopVoice();
    setChatOpen(true);
    setChatError(null);
    void ensureSession().then((id) => !id && setChatError("小灯没连上，等一下再试"));
  };
  const messageCount = useChat((s) => (s.session?.id === sessionId ? s.messages.length : 0));
  const streaming = useChat((s) => !!s.streamingId);
  const send = useChat((s) => s.send);
  const firstAsk = lessonTitle ? `我想学教材里的「${lessonTitle}」这一课，先给我简单讲讲吧` : "这一课讲什么？先给我简单讲讲吧";
  const askEntry = scene?.ask && scene.ask.label ? scene.ask : null;
  const titleEntry = scene?.title && scene.title.type === "object" ? scene.title : null;
  const askBtn = (
    <button type="button" className="g-ask ghost" onClick={openChat}>
      问问小灯
    </button>
  );

  return (
    <GameRoot gameStyle={gameStyle}>
      <Stage image={scene?.scene.image_url ?? null} aspect={scene?.scene.aspect} gameStyle={gameStyle} alt={title}>
        {titleEntry && !narrow && <TitleBoard entry={titleEntry} teen={teen} />}
        {askEntry && !narrow && <Entry activity={{ id: "ask", kind: "chat", core: false, entry: askEntry }} teen={teen} done={false} hint onOpen={openChat} />}
      </Stage>
      {askEntry && narrow && (
        <div className="g-tray">
          <Entry activity={{ id: "ask", kind: "chat", core: false, entry: { ...askEntry, type: "bubble" } }} teen={teen} done={false} hint tray onOpen={openChat} />
        </div>
      )}

      <Hud>
        <RoundButton
          label="回到闯关地图"
          onClick={() => {
            stopVoice();
            router.push(mapHref);
          }}
        >
          <BackIcon />
        </RoundButton>
        <div className="g-hud-mid">
          <Ribbon title={title} sub={sub ? `${sub} · 暂未收录` : "暂未收录"} />
        </div>
        <div className="g-fs-hudspace" aria-hidden />
      </Hud>

      <LampGuide
        teen={teen}
        caption={caption ?? (!scene && !failed ? "正在布置场景…" : null)}
        onCaptionClose={() => setCaption(null)}
        onLampClick={ask}
        onAsk={blocked ? undefined : ask}
        onReplay={intro && caption === intro.text ? () => void say(intro.text, { voiceUrl: intro.voice_url, profileId }) : undefined}
        extra={!askEntry && (scene || failed) ? askBtn : undefined}
        className="g-scene-lamp"
      />

      <GameSheet open={chatOpen} onClose={() => setChatOpen(false)} title="问问小灯" tag={lessonTitle || undefined} tall narrow className="g-fs-sheet">
        <div className="g-fs-chat">
          {messageCount === 0 && (
            <div className="g-fs-suggest">
              <span>可以这样问：</span>
              <button type="button" className={cn("g-btn sm", !teen && "sun")} disabled={!sessionId || streaming} onClick={() => void send(firstAsk)}>
                {firstAsk}
              </button>
            </div>
          )}
          {chatError && <p className="g-note">{chatError}</p>}
          <LampPanel variant="page" emptyText="这一课还没收录进小灯的课程里，不过可以直接问我。" className="g-fs-panel" />
        </div>
      </GameSheet>

      <CallSheet call={call} onClose={close} />
    </GameRoot>
  );
}

function useNarrow(): boolean {
  const [narrow, setNarrow] = useState(false);
  useEffect(() => {
    const mq = window.matchMedia("(max-width: 760px)");
    const on = () => setNarrow(mq.matches);
    on();
    mq.addEventListener("change", on);
    return () => mq.removeEventListener("change", on);
  }, []);
  return narrow;
}

/** 告示牌 / 玻璃板上只展示的字（课号课名 + 一行小字），样式同场景课的物件入口（skin） */
function TitleBoard({ entry, teen }: { entry: SceneEntry; teen: boolean }) {
  const skin = entry.skin || (teen ? "glass" : "wood");
  const style: CSSProperties = { left: `${entry.x}%`, top: `${entry.y}%`, width: `${entry.w ?? 18}%`, height: `${entry.h ?? 18}%` };
  return (
    <div className={cn("g-obj g-hot g-fs-title", `skin-${skin}`)} style={style} aria-label={[entry.label, entry.sub].filter(Boolean).join("：")}>
      <b>{entry.label}</b>
      {entry.sub && <span>{entry.sub}</span>}
    </div>
  );
}
