"use client";

// /course/[topicId]?tb=&lesson=（K12，profile.scene_style 有值）：场景课（施工-游戏 §1"场景课"、§4.2）。
// 整屏这一课的场景插画（cover），入口 = 画面物件 + 漂浮气泡（坐标 = 插画百分比，配置来自
// GET /api/pack/{pack}/textbooks/{tb}/lessons/{lesson}/scene；后端没有专属场景时给 _defaults；接口不通时前端拼一个通用场景）。
// 流程：进场小灯说开场白（预合成配音 + 字幕）→ 点入口 → 面板里展开活动：
//   notes = 讲义卡片（场景配置的 cards；通用场景按讲义 markdown 切），看完调一次 /api/lesson/activity 记事件；
//   其余 = POST /api/lesson/activity {session_id, activity_id} → {artifact}（预制产物，已写进本节会话），ArtifactFrame 渲染，
//   产物事件照常走 chat store 上报学习记录；接口不通时退回"替学生对小灯说一句"让模型现做（chat store 的老路）。
// → 完成（quiz_result / play_done / story_done / 演示播完 / 编程全对 / 讲义翻完）入口打勾、顶栏星星 +1、小灯跳一下并指下一个；
// → core 活动全做完冒出"领星星"宝箱 → 过关页（星级 + 小结 + 贴纸）→ 去下一关 / 回地图。
// 小灯：点它或"按住问小灯" = 实时语音通话（本节上课会话）；会话以 quiet 模式加载（不自动开场 / 点评 / 小结，台词全由场景配置给）。
// 打字问：字幕气泡里的输入框 / 收起后的"打字问"胶囊 / 通用场景的"问问小灯"物件 → 游戏版问小灯界面（ask-screen.tsx，同一个上课会话）；
// 那里出的产物在界面自己的游戏面板里看，不经 viaChat（viaChat 只认活动面板替学生发起的那一句）。
// 学习资料（material 活动，入口 type dock）：顶栏右侧"学习资料"按钮 → 面板（materials-panel.tsx）：预生成讲义 / 课件 / 习题
// 点开即得、可下载，教学视频直接播，"让小灯现做一份"现场调模型；打开一份资料就算完成（不是 core，不影响过关）。
// 手机（≤ 760）：入口挪到底部横排、面板全屏。

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { api, type Artifact, type JudgeResult, type Textbook, type WidgetEvent } from "@/lib/api";
import { ArtifactFrame } from "@/components/workspace/artifact-frame";
import { gameApi, normalizeScene, type NotesCard, type Scene, type SceneActivity, type SceneEntry, type SceneProgress, type SceneStyle } from "@/lib/game";
import { lessonHref, useLessonSession } from "@/lib/lesson";
import { say, stopVoice } from "@/lib/voice";
import { useChat } from "@/store/chat";
import { findLesson, useCourse } from "@/store/course";
import { useLearning } from "@/store/learning";
import type { Profile } from "@/lib/api";
import { GameRoot, Stage } from "./stage";
import { Hud, Ribbon, RoundButton, StarPill } from "./hud";
import { BackIcon, ChestIcon } from "./icons";
import { Entry } from "./entry";
import { CallSheet, LampGuide, useLampCall } from "./lamp-guide";
import { AskScreen, useAskLamp } from "./ask-screen";
import { GameSheet } from "./sheet";
import { NotesCards, markdownCards } from "./notes-cards";
import { WinContent } from "./win-sheet";
import { MaterialsDock, MaterialsPanel } from "./materials-panel";
import { confetti } from "./confetti";
import { cn } from "@/lib/utils";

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

/** 场景接口不通时（后端还没上 / 出错）：按学段开放的模态拼一个通用场景，入口位置用通用布局 */
function fallbackScene(profile: Profile | null, title: string, style: SceneStyle): Scene {
  const m = new Set(profile?.modalities ?? []);
  const teen = style === "teen";
  const acts: SceneActivity[] = [
    {
      id: "notes",
      kind: "notes",
      core: true,
      entry: { type: "object", x: 3, y: 26, w: 22, h: 24, skin: teen ? "glass" : "wood", label: teen ? "原理板" : "讲一讲", sub: title },
    },
  ];
  const bubbles: [string, string, string, boolean][] = [
    ["animation", "animation", "看动画", true],
    ["story", "storybook", "听故事", false],
    ["quiz", "game", teen ? "测一测" : "考考你", true],
    ["code", "codelab", "写代码", false],
  ];
  const spots = [
    [36, 24],
    [52, 34],
    [68, 24],
    [82, 40],
  ];
  let k = 0;
  for (const [kind, mod, label, core] of bubbles) {
    if (!m.has(mod)) continue;
    const [x, y] = spots[k++];
    acts.push({ id: kind, kind, core, entry: { type: "bubble", x, y, label } });
  }
  return {
    image_url: null,
    style,
    title,
    intro: { text: `这一课是「${title}」。先去${acts[0].entry.label}，再挑个泡泡玩吧！有不懂的就点我问。` },
    why_hint: null,
    summary: null,
    sticker: null,
    activities: acts,
    done: [],
    generic: true,
  };
}

/** 接口不通时让小灯现做的那句话 */
function chatRequest(a: SceneActivity, title: string): string {
  switch (a.kind) {
    case "animation":
      return "开始演示";
    case "story":
      return `给我讲个关于「${title}」的绘本故事`;
    case "code":
      return "给我一道编程题";
    case "material":
      return "给我一份这节课的讲义";
    default:
      return "出几道练习题考考我";
  }
}

export function SceneLessonView({ topicId, gameStyle }: { topicId: string; gameStyle: SceneStyle }) {
  const router = useRouter();
  const search = useSearchParams();
  const tbParam = search.get("tb");
  const lessonParam = search.get("lesson");
  const teen = gameStyle === "teen";
  const narrow = useNarrow();

  const packId = useLearning((s) => s.packId);
  const profileId = useLearning((s) => s.profileId);
  const profile = useLearning((s) => s.profile);
  const currentTbId = useLearning((s) => s.textbookId);
  const currentTextbook = useCourse((s) => s.textbook);
  const loadTextbook = useCourse((s) => s.loadTextbook);
  useEffect(() => {
    void loadTextbook();
  }, [loadTextbook]);

  // 教材：地址里的 tb 不是当前教材就单独拉
  const tbId = tbParam ?? currentTbId;
  const otherTb = tbParam && tbParam !== currentTbId ? tbParam : null;
  const [extraTb, setExtraTb] = useState<Textbook | null>(null);
  useEffect(() => {
    setExtraTb(null);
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
  const place = useMemo(() => findLesson(textbook, { lessonId: lessonParam, topicId }), [textbook, lessonParam, topicId]);
  const lessonId = place?.lesson.id ?? lessonParam;
  const lessonTitle = place ? `${place.lesson.number} ${place.lesson.title}`.trim() : "";

  const { sessionId, error: sessionError } = useLessonSession(topicId, true, { textbookId: tbId, lessonId, quiet: true });

  // ---------------- 场景配置
  const sceneKey = packId && tbId && lessonId ? `${packId}/${tbId}/${lessonId}/${profileId}` : null;
  const [scene, setScene] = useState<{ key: string; scene: Scene } | null>(null);
  useEffect(() => {
    if (!sceneKey || !packId || !tbId || !lessonId) return;
    let alive = true;
    gameApi
      .scene(packId, tbId, lessonId, profileId)
      .then((raw) => normalizeScene(raw, gameStyle))
      .catch(() => null)
      .then((s) => {
        if (!alive) return;
        setScene({ key: sceneKey, scene: s ?? fallbackScene(useLearning.getState().profile, place?.lesson.title ?? "", gameStyle) });
      });
    return () => {
      alive = false;
    };
    // place 只取课名做兜底
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [sceneKey, gameStyle]);
  // 课不在教材里（只有知识点）：直接用通用场景
  const sc: Scene | null = useMemo(() => {
    if (scene && scene.key === sceneKey) return scene.scene;
    if (textbook && !lessonId) return fallbackScene(profile, topicId, gameStyle);
    return null;
  }, [scene, sceneKey, textbook, lessonId, profile, topicId, gameStyle]);
  const allActivities = useMemo(() => sc?.activities ?? [], [sc]);
  // dock 入口（学习资料）不在插画上，单独画在顶栏；其余活动照旧
  const activities = useMemo(() => allActivities.filter((a) => a.entry.type !== "dock"), [allActivities]);
  const docks = useMemo(() => allActivities.filter((a) => a.entry.type === "dock"), [allActivities]);
  const coreIds = useMemo(() => {
    const core = activities.filter((a) => a.core);
    return (core.length ? core : activities).map((a) => a.id);
  }, [activities]);

  // ---------------- 完成状态：后端本课进度（SceneProgress）∪ 本页刚完成的；
  // 演示 / 绘本 / 资料打开即算完成（后端如此），但要等播完 / 翻完 / 关上面板才在场景里打勾、夸一句（pending）
  const [server, setServer] = useState<SceneProgress | null>(null);
  const [local, setLocal] = useState<Set<string>>(new Set());
  const [pending, setPending] = useState<Set<string>>(new Set());
  const [actStars, setActStars] = useState<Record<string, number>>({});
  const refreshProgress = useCallback(
    (delay = 0) => {
      if (!tbId || !lessonId) return;
      window.setTimeout(() => {
        gameApi
          .progress(tbId, lessonId)
          .then(setServer)
          .catch(() => undefined);
      }, delay);
    },
    [tbId, lessonId],
  );
  useEffect(() => {
    setServer(null);
    setLocal(new Set());
    setPending(new Set());
    if (sessionId) refreshProgress();
  }, [sessionId, refreshProgress]);
  const done = useMemo(() => {
    const d = new Set<string>([...(server?.done ?? []), ...local]);
    pending.forEach((id) => d.delete(id));
    return d;
  }, [server, local, pending]);

  // ---------------- 小灯
  const [caption, setCaption] = useState<string | null>(null);
  const [cheer, setCheer] = useState(0);
  const speak = useCallback(
    (text: string, voiceUrl?: string | null) => {
      setCaption(text);
      void say(text, { voiceUrl, profileId });
    },
    [profileId],
  );
  const introFor = useRef<string | null>(null);
  useEffect(() => {
    if (!sc || !sceneKey || introFor.current === sceneKey) return;
    introFor.current = sceneKey;
    if (sc.intro) speak(sc.intro.text, sc.intro.voice_url);
  }, [sc, sceneKey, speak]);
  useEffect(() => () => stopVoice(), []);

  const { call, start: startCall, close: closeCall, blocked } = useLampCall(sessionId);
  const ask = () => {
    void startCall().then((err) => {
      if (err) speak(sc?.why_hint ? `${sc.why_hint.text}（${err}）` : err);
    });
  };

  // ---------------- 活动面板
  const [openId, setOpenId] = useState<string | null>(null);
  const [frames, setFrames] = useState<Record<string, Artifact>>({});
  const [loading, setLoading] = useState<Record<string, boolean>>({});
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [notesCards, setNotesCards] = useState<Record<string, { cards: NotesCard[]; markdown: boolean }>>({});
  const requested = useRef<Set<string>>(new Set());
  /** 接口不通时走聊天现做：等 chat store 里冒出新产物 */
  const viaChat = useRef<{ activityId: string; known: Set<string> } | null>(null);
  const chatArtifacts = useChat((s) => s.artifacts);
  const artifactAct = useRef<Record<string, string>>({});

  const current = allActivities.find((a) => a.id === openId) ?? null;
  /** 学习资料面板里打开过资料（后端已记"打开即算"）的活动 id */
  const [matOpened, setMatOpened] = useState<Set<string>>(new Set());
  const [win, setWin] = useState(false);
  const sheetOpen = !!current || win;
  // 打字问小灯 / "问问小灯"物件（通用场景里空着的黑板 / 平板）：游戏版问小灯界面，用本课的上课会话
  const askLamp = useAskLamp(sessionId);
  const askEntry = sc?.ask_entry && sc.ask_entry.label ? sc.ask_entry : null;
  const openAsk = () => askLamp.ask();

  const assign = useCallback((activityId: string, art: Artifact) => {
    artifactAct.current[art.id] = activityId;
    setFrames((f) => ({ ...f, [activityId]: art }));
    setLoading((l) => ({ ...l, [activityId]: false }));
  }, []);

  /** 接口说没有预制内容 / 接口不通：替学生对小灯说一句，让模型现做（产物落到本节会话里再接过来） */
  const askChat = useCallback(
    (a: SceneActivity, ask: string | null, err?: string) => {
      const chat = useChat.getState();
      if (chat.session?.id === sessionId && !chat.streamingId) {
        viaChat.current = { activityId: a.id, known: new Set(chat.artifacts.map((x) => x.id)) };
        void chat.send(ask || chatRequest(a, place?.lesson.title ?? topicId));
      } else {
        setLoading((l) => ({ ...l, [a.id]: false }));
        setErrors((er) => ({ ...er, [a.id]: err ?? "小灯正忙，等一下再试" }));
      }
    },
    [sessionId, place, topicId],
  );

  const request = useCallback(
    (a: SceneActivity, fresh = false) => {
      if (!sessionId) return;
      requested.current.add(a.id);
      setLoading((l) => ({ ...l, [a.id]: true }));
      setErrors((e) => ({ ...e, [a.id]: "" }));
      gameApi
        .activity({ session_id: sessionId, activity_id: a.id, textbook_id: tbId, lesson_id: lessonId, ...(fresh ? { new: true } : {}) })
        .then((r) => {
          if (r.progress) setServer(r.progress);
          if (r.artifact) assign(a.id, r.artifact);
          else if (r.fallback) askChat(a, r.fallback.ask);
          else {
            setLoading((l) => ({ ...l, [a.id]: false }));
            setErrors((e) => ({ ...e, [a.id]: "这个活动还没准备好" }));
          }
        })
        .catch((e: Error) => askChat(a, null, e.message));
    },
    [sessionId, tbId, lessonId, assign, askChat],
  );

  useEffect(() => {
    const v = viaChat.current;
    if (!v) return;
    const fresh = chatArtifacts.filter((x) => !v.known.has(x.id));
    if (!fresh.length) return;
    viaChat.current = null;
    assign(v.activityId, fresh.at(-1)!);
  }, [chatArtifacts, assign]);
  // 现做失败（流结束了还没产物）
  const streaming = useChat((s) => !!s.streamingId);
  useEffect(() => {
    const v = viaChat.current;
    if (!v || streaming) return;
    const t = window.setTimeout(() => {
      if (viaChat.current !== v) return;
      viaChat.current = null;
      setLoading((l) => ({ ...l, [v.activityId]: false }));
      setErrors((e) => ({ ...e, [v.activityId]: "小灯这次没做出来，再试一次吧" }));
    }, 1500);
    return () => window.clearTimeout(t);
  }, [streaming]);

  // 打开了、会话也好了、还没产物 → 去要
  useEffect(() => {
    if (!current || !sessionId || current.kind === "notes" || current.kind === "material") return;
    if (frames[current.id] || requested.current.has(current.id)) return;
    request(current);
  }, [current, sessionId, frames, request]);

  // notes：场景配置没卡片 → 讲义 markdown 切卡片
  useEffect(() => {
    if (!current || current.kind !== "notes" || notesCards[current.id]) return;
    if (current.cards?.length) {
      setNotesCards((n) => ({ ...n, [current.id]: { cards: current.cards!, markdown: false } }));
      return;
    }
    const topic = current.topic || topicId;
    (current.notes_url ? gameApi.notes(current.notes_url) : api.notes(topic))
      .then((r) => setNotesCards((n) => ({ ...n, [current.id]: { cards: markdownCards(r.markdown), markdown: true } })))
      .catch(() => setNotesCards((n) => ({ ...n, [current.id]: { cards: [], markdown: false } })));
  }, [current, notesCards, topicId]);

  const [matMounted, setMatMounted] = useState<Set<string>>(new Set());
  const open = (a: SceneActivity) => {
    stopVoice();
    setCaption(null);
    setOpenId(a.id);
    if (a.kind === "material") setMatMounted((m) => (m.has(a.id) ? m : new Set(m).add(a.id)));
    // 演示 / 绘本 / 资料：后端打开即记完成，场景里等播完（或关上面板）再打勾
    // 学习资料不进 pending：面板里打开过一份资料（matOpened），关面板时再打勾
    if (!done.has(a.id) && (a.kind === "animation" || a.kind === "story")) {
      setPending((p) => new Set(p).add(a.id));
    }
  };
  // ---------------- 完成
  const nextTodo = useCallback(
    (d: Set<string>) => {
      const core = activities.filter((a) => coreIds.includes(a.id) && !d.has(a.id));
      return core[0] ?? activities.find((a) => !d.has(a.id)) ?? null;
    },
    [activities, coreIds],
  );
  const doneRef = useRef(done);
  useEffect(() => {
    doneRef.current = done;
  }, [done]);
  const markDone = useCallback(
    (activityId: string | undefined, stars?: number) => {
      if (!activityId) return;
      if (typeof stars === "number") setActStars((s) => ({ ...s, [activityId]: Math.max(s[activityId] ?? 0, stars) }));
      setPending((p) => {
        if (!p.has(activityId)) return p;
        const np = new Set(p);
        np.delete(activityId);
        return np;
      });
      // 学习事件由 chat store 异步上报，稍等再拉一次本课进度（星星 / 过关以后端为准）
      refreshProgress(1200);
      void loadTextbook(true);
      if (doneRef.current.has(activityId)) return;
      const nd = new Set(doneRef.current);
      nd.add(activityId);
      doneRef.current = nd;
      setLocal((l) => new Set(l).add(activityId));
      setCheer((c) => c + 1);
      const allCore = coreIds.every((id) => nd.has(id));
      const next = nextTodo(nd);
      const line = allCore
        ? teen
          ? "这一课的核心任务都完成了，去领星星吧。"
          : "太棒了！核心任务都完成啦，快去点宝箱领星星！"
        : next
          ? teen
            ? `完成。下一步：${next.entry.label}。`
            : `做得好！接下来去「${next.entry.label}」吧。`
          : null;
      if (line) setCaption(line);
    },
    [coreIds, nextTodo, teen, loadTextbook, refreshProgress],
  );

  const closeSheet = useCallback(() => {
    stopVoice();
    if (openId && pending.has(openId) && frames[openId]) markDone(openId);
    if (openId && matOpened.has(openId) && !done.has(openId)) markDone(openId);
    setOpenId(null);
    setWin(false);
  }, [openId, pending, frames, matOpened, done, markDone]);

  const reportWidgetEvent = useChat((s) => s.reportWidgetEvent);
  const reportCodeSubmit = useChat((s) => s.reportCodeSubmit);
  const setProgress = useChat((s) => s.setProgress);
  const setWorkspaceState = useChat((s) => s.setWorkspaceState);

  const onWidgetEvent = useCallback(
    (art: Artifact, ev: WidgetEvent, reply: (state: Record<string, unknown>) => void) => {
      const actId = artifactAct.current[art.id];
      if (ev.event === "quiz_more") {
        // 再来一组：重新要一次这个活动（后端按题库换一组），不走聊天
        const a = activities.find((x) => x.id === actId);
        if (a) request(a, true);
        return;
      }
      reportWidgetEvent(art, ev, reply);
      const stars = typeof ev.stars === "number" ? ev.stars : undefined;
      switch (ev.event) {
        case "quiz_result":
          if (ev.retry !== true) markDone(actId, stars);
          break;
        case "play_done":
          markDone(actId, stars);
          break;
        case "animation_finished":
        case "demo_done":
        case "story_done":
          markDone(actId);
          break;
      }
    },
    [activities, request, reportWidgetEvent, markDone],
  );
  const codeActivity = useRef<string | null>(null);
  const onCodeSubmitted = useCallback(
    (res: JudgeResult) => {
      reportCodeSubmit(res);
      if (res.status === "ok" && res.total > 0 && res.passed === res.total) markDone(codeActivity.current ?? undefined);
    },
    [reportCodeSubmit, markDone],
  );
  useEffect(() => {
    if (current?.kind === "code") codeActivity.current = current.id;
  }, [current]);

  const finishNotes = (a: SceneActivity) => {
    closeSheet();
    markDone(a.id);
    if (sessionId) {
      void gameApi
        .activity({ session_id: sessionId, activity_id: a.id, textbook_id: tbId, lesson_id: lessonId })
        .then((r) => r.progress && setServer(r.progress))
        .catch(() => undefined);
    }
  };

  // ---------------- 过关
  const allCore = (coreIds.length > 0 && coreIds.every((id) => done.has(id))) || (!!server?.passed && pending.size === 0);
  const coreDone = coreIds.filter((id) => done.has(id)).length;
  // 星级以后端为准（core 里有成绩的活动最好星级取最低，最少 1）；后端还没算到就按本页成绩估
  const starVals = Object.values(actStars);
  const winStars = server?.passed && server.stars > 0 ? server.stars : starVals.length ? Math.max(1, Math.min(3, Math.min(...starVals))) : 3;
  const nextLesson = useMemo(() => {
    if (!textbook || !place) return null;
    const all = textbook.units.flatMap((u) => u.lessons);
    const i = all.findIndex((l) => l.id === place.lesson.id);
    return all.slice(i + 1).find((l) => l.topics.length > 0) ?? null;
  }, [textbook, place]);
  const mapHref = place ? `/course?unit=${encodeURIComponent(place.unit.id)}` : "/course";
  const openWin = () => {
    stopVoice();
    setOpenId(null);
    setWin(true);
    confetti();
    setCheer((c) => c + 1);
    if (sc?.summary) void say(sc.summary.text, { voiceUrl: sc.summary.voice_url, profileId });
    refreshProgress();
    void loadTextbook(true);
  };
  const goNext = () => {
    stopVoice();
    if (nextLesson) router.push(lessonHref(nextLesson.topics[0].id, { textbookId: tbId, lessonId: nextLesson.id }));
    else router.push(mapHref);
  };

  // ---------------- 渲染
  const hintId = nextTodo(done)?.id ?? null;
  const entries = activities.map((a, i) => (
    <Entry key={a.id} activity={a} teen={teen} done={done.has(a.id)} hint={a.id === hintId} tray={narrow} delay={i * 0.8} onOpen={() => open(a)} />
  ));
  if (askEntry) {
    entries.push(
      <Entry
        key="__ask"
        activity={{ id: "__ask", kind: "chat", core: false, entry: narrow ? { ...askEntry, type: "bubble" } : askEntry }}
        teen={teen}
        done={false}
        hint={false}
        tray={narrow}
        onOpen={openAsk}
      />,
    );
  }
  const askTopic = place?.lesson.topics.find((t) => t.id === topicId)?.title ?? place?.lesson.title ?? "";
  const firstAsk = askTopic ? `「${askTopic}」我还没太懂，再给我讲简单一点吧` : "这一课我还没太懂，再给我讲简单一点吧";
  const chestAt = chestSpot(teen, [...activities.map((a) => a.entry), ...(askEntry ? [askEntry] : [])]);
  const chest = allCore ? (
    teen ? (
      <button type="button" className="g-gpill chest" style={narrow ? undefined : chestAt} onClick={openWin}>
        <span className="gi">
          <ChestIcon style={{ width: 26, height: 26 }} />
        </span>
        <span>
          <b>领星星</b>
          <small>本课小结</small>
        </span>
      </button>
    ) : (
      <button type="button" className="g-bubble chest hint" style={narrow ? undefined : chestAt} onClick={openWin}>
        <ChestIcon className="b-ic" />
        <span className="b-t">领星星</span>
        <span className="b-s">本课小结</span>
      </button>
    )
  ) : null;

  const title = sc?.title || lessonTitle || topicId;
  const sub = place ? `${place.unit.number} · ${place.unit.title}` : null;

  return (
    <GameRoot gameStyle={gameStyle}>
      <Stage image={sc?.image_url ?? null} aspect={sc?.aspect} gameStyle={gameStyle} alt={title}>
        {!narrow && entries}
        {!narrow && chest}
      </Stage>

      <Hud>
        <RoundButton label="回到闯关地图" onClick={() => router.push(mapHref)}>
          <BackIcon />
        </RoundButton>
        <div className="g-hud-mid">
          <Ribbon title={title} sub={sub} />
        </div>
        {docks.map((a) => (
          <MaterialsDock key={a.id} label={a.entry.label} sub={narrow ? null : a.entry.sub} done={done.has(a.id)} onOpen={() => open(a)} />
        ))}
        <StarPill value={coreDone} total={coreIds.length || null} />
      </Hud>

      {narrow && (
        <div className="g-tray">
          {chest}
          {entries}
        </div>
      )}

      <LampGuide
        teen={teen}
        caption={caption ?? (sessionError ? `小灯没连上：${sessionError}` : !sc ? "正在布置场景…" : null)}
        onCaptionClose={() => setCaption(null)}
        onLampClick={ask}
        onAsk={blocked ? undefined : ask}
        onReplay={sc?.intro && caption === sc.intro.text ? () => speak(sc.intro!.text, sc.intro!.voice_url) : undefined}
        cheer={cheer}
        onType={askLamp.ask}
        className="g-scene-lamp"
      />

      <GameSheet
        open={sheetOpen}
        onClose={closeSheet}
        title={win ? undefined : (current?.title ?? current?.entry.label)}
        tag={win ? undefined : current?.entry.sub}
        tall={!win && !!current && current.kind !== "notes"}
        className={current?.kind === "material" && !win ? "gm-sheet" : undefined}
        narrow={false}
        label={win ? "过关" : undefined}
      >
        {win ? (
          <WinContent
            title={`${place?.lesson.number ?? ""} 过关！`.trim()}
            stars={winStars}
            summary={sc?.summary?.text}
            sticker={sc?.sticker?.title}
            nextLabel={nextLesson ? "去下一关 →" : "回到地图 →"}
            onStay={closeSheet}
            onNext={goNext}
          />
        ) : current?.kind === "notes" ? (
          notesCards[current.id] ? (
            <NotesCards
              key={current.id}
              cards={notesCards[current.id].cards}
              markdown={notesCards[current.id].markdown}
              teen={teen}
              active={sheetOpen}
              onSpeak={(t, url) => void say(t, { voiceUrl: url, profileId })}
              onFinish={() => finishNotes(current)}
            />
          ) : (
            <Loading teen={teen} />
          )
        ) : current?.kind === "material" ? null : current && !frames[current.id] ? (
          errors[current.id] ? (
            <div className="g-loading">
              <div>
                {errors[current.id]}
                <div style={{ marginTop: 16 }}>
                  <button type="button" className="g-btn" onClick={() => request(current)}>
                    再试一次
                  </button>
                </div>
              </div>
            </div>
          ) : (
            <Loading teen={teen} waiting={!!loading[current.id] || !sessionId} />
          )
        ) : null}
        {/* 学习资料面板：打开过就一直挂着（现做中的请求、选中的资料、视频播放位置都保留） */}
        {docks.map((a) =>
          matMounted.has(a.id) ? (
            <div key={a.id} className="gm-host" hidden={win || openId !== a.id}>
              <MaterialsPanel
                activity={a}
                sessionId={sessionId}
                textbookId={tbId}
                lessonId={lessonId}
                teen={teen}
                active={!win && openId === a.id && sheetOpen}
                onOpened={() => setMatOpened((m) => (m.has(a.id) ? m : new Set(m).add(a.id)))}
              />
            </div>
          ) : null,
        )}
        {/* 打开过的产物都挂着（hidden 切换）：做到一半的题、写了一半的代码、播放位置都保留 */}
        {Object.entries(frames).map(([actId, art]) => {
          const visible = !win && openId === actId;
          return (
            <div key={art.id} className="g-frame" hidden={!visible}>
              <ArtifactFrame
                artifact={art}
                sessionId={sessionId}
                headless
                active={visible && sheetOpen}
                height="100%"
                className={cn("h-full")}
                onWidgetEvent={onWidgetEvent}
                onProgress={setProgress}
                onState={setWorkspaceState}
                onCodeSubmitted={onCodeSubmitted}
              />
            </div>
          );
        })}
      </GameSheet>

      <AskScreen
        ctl={{ ...askLamp, open: askLamp.open && !sheetOpen }}
        teen={teen}
        title={askEntry?.label || undefined}
        tag={title}
        suggestions={[firstAsk]}
        emptyText={teen ? "这一课哪里不懂，直接问我。" : "这一课哪里不懂，直接问我就行！"}
      />

      <CallSheet call={call} onClose={closeCall} />
    </GameRoot>
  );
}

/** "领星星"宝箱放哪：按顺序试几个右下方的位置，挑第一个不压住入口（物件热区 / 气泡）的；都压住就用第一个 */
function chestSpot(teen: boolean, entries: SceneEntry[]): { left: string; top: string } {
  const spots: [number, number][] = teen
    ? [[86, 72], [86, 82], [70, 82], [55, 82]]
    : [[89.5, 70], [89.5, 81], [74, 81], [58, 81]];
  // 宝箱大约占 ±6% × ±6%（气泡）/ ±6% × ±4%（玻璃药丸）
  const hw = 6, hh = teen ? 4.5 : 6.5;
  const boxOf = (e: SceneEntry): [number, number, number, number] =>
    e.type === "object" ? [e.x, e.y, e.x + (e.w ?? 18), e.y + (e.h ?? 18)] : [e.x - 6, e.y - 6, e.x + 6, e.y + 6];
  const hits = (x: number, y: number) =>
    entries.some((e) => {
      const [x0, y0, x1, y1] = boxOf(e);
      return x - hw < x1 && x0 < x + hw && y - hh < y1 && y0 < y + hh;
    });
  const [x, y] = spots.find(([sx, sy]) => !hits(sx, sy)) ?? spots[0];
  return { left: `${x}%`, top: `${y}%` };
}

function Loading({ teen, waiting = true }: { teen: boolean; waiting?: boolean }) {
  return (
    <div className="g-loading" role="status">
      <div>
        {waiting ? (teen ? "正在准备…" : "小灯正在准备…") : ""}
        <div>
          <span className="g-dots-load" aria-hidden>
            <i />
            <i />
            <i />
          </span>
        </div>
      </div>
    </div>
  );
}
