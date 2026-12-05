"use client";

// 首页（K12，profile.scene_style 有值）："小灯的家"（施工-游戏 §4.2）——和场景课同一种形态：整屏插画（cover），入口是画里的物件，
// 文字"写"在物件上（坐标 = 插画百分比，见 home-layout.ts；插画 public/game/home-<kid|teen>.webp 由 tools/scenegen/home_art.py 生成）。
// kid = 白天山坡上的树屋小院，teen = 夜晚山顶的小天文台。物件：
//   大告示牌 / 发光屏 = 继续闯关（第一个没过关的已收录课 + "出发！"；全部过关换一句话、去地图）；
//   卷轴地图 / 星图 = 闯关地图；望远镜 = 知识星图；奖杯柜（铭牌上写徽章数 · 连续天数）= 我的成就；
//   软木布告栏 = 推荐下一课 / 该复习了（/api/learner/recommend，各 2～3 条，点了进那一课；没有就一句鼓励）；
//   小灯站在左下空地上：问候字幕 + 配音，"按住问小灯" / 点小灯 = 实时通话（自由提问会话）；
//   字幕气泡里还能打字问（收起后小灯旁有"打字问"胶囊）→ 游戏版问小灯界面（ask-screen.tsx，同一个自由提问会话）。
// 顶栏：左上头像（菜单：换学段 / 教材、学习报告、退出），右上连续天数火苗 + 星星总数。
// 手机竖屏（≤ 760 宽或竖屏）：插画在上（只露中间一段）+ 小灯字幕叠在图上，下面入口纵向排列。

import { useEffect, useMemo, useRef, useState, type CSSProperties } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { api, type LearnerAchievements, type LearnerRecommend, type RecommendItem, type Textbook } from "@/lib/api";
import { lessonPassed, type SceneStyle } from "@/lib/game";
import { lessonHref } from "@/lib/lesson";
import { say, stopVoice } from "@/lib/voice";
import { useAuth } from "@/store/auth";
import { shortVolume, stageOf, useCatalog } from "@/store/catalog";
import { findLesson, useCourse } from "@/store/course";
import { learningKey, useLearning } from "@/store/learning";
import { displayName } from "@/components/shell/account-menu";
import { GameRoot } from "./stage";
import { Hud, StarPill } from "./hud";
import { EntryIcon } from "./icons";
import { CallSheet, LampGuide, freeCallSession, useLampCall } from "./lamp-guide";
import { AskScreen, useAskLamp } from "./ask-screen";
import { HOME_LAYOUT, boxStyle, unionBox, type HomeLayout } from "./home-layout";
import { cn } from "@/lib/utils";

function greet(d = new Date()) {
  const h = d.getHours();
  return h < 5 ? "晚上好" : h < 11 ? "早上好" : h < 13 ? "中午好" : h < 18 ? "下午好" : "晚上好";
}

/** 手机 / 竖屏：插画放不下物件入口，改成"图在上 + 入口纵排" */
function usePortrait(): boolean {
  const [on, setOn] = useState(false);
  useEffect(() => {
    const mq = window.matchMedia("(max-width: 760px), (max-aspect-ratio: 1/1)");
    const f = () => setOn(mq.matches);
    f();
    mq.addEventListener("change", f);
    return () => mq.removeEventListener("change", f);
  }, []);
  return on;
}

type Cont = { unit: Textbook["units"][number]; lesson: Textbook["units"][number]["lessons"][number]; allDone: boolean };

export function GameHome({ gameStyle }: { gameStyle: SceneStyle }) {
  const router = useRouter();
  const teen = gameStyle === "teen";
  const L = HOME_LAYOUT[gameStyle];
  const portrait = usePortrait();
  const user = useAuth((s) => s.user);
  const logout = useAuth((s) => s.logout);
  const textbook = useCourse((s) => s.textbook);
  const loadTextbook = useCourse((s) => s.loadTextbook);
  const key = useLearning((s) => (s.ready ? learningKey(s) : null));
  const textbookId = useLearning((s) => s.textbookId);
  const profileId = useLearning((s) => s.profileId);
  const stageId = useLearning((s) => s.stageId);
  const catalog = useCatalog((s) => s.catalog);
  const openPanel = useCatalog((s) => s.openPanel);

  useEffect(() => {
    void loadTextbook(true);
  }, [loadTextbook]);

  const [ach, setAch] = useState<LearnerAchievements | null>(null);
  const [rec, setRec] = useState<LearnerRecommend | null>(null);
  const [recFailed, setRecFailed] = useState(false);
  useEffect(() => {
    if (!key) return;
    let alive = true;
    api
      .achievements()
      .then((a) => alive && setAch(a))
      .catch(() => undefined);
    api
      .recommend()
      .then((r) => alive && setRec(r))
      .catch(() => alive && setRecFailed(true));
    return () => {
      alive = false;
    };
  }, [key]);

  // 继续闯关：第一个没过关的已收录课；全部过关 = allDone（指第一个已收录课，告示牌换一句话）
  const cont = useMemo<Cont | null>(() => {
    if (!textbook) return null;
    for (const unit of textbook.units) {
      for (const lesson of unit.lessons) if (lesson.topics.length && !lessonPassed(lesson)) return { unit, lesson, allDone: false };
    }
    const unit = textbook.units.find((u) => u.lessons.some((l) => l.topics.length));
    const lesson = unit?.lessons.find((l) => l.topics.length);
    return unit && lesson ? { unit, lesson, allDone: true } : null;
  }, [textbook]);
  const stars = useMemo(() => (textbook ? textbook.units.reduce((n, u) => n + (u.stars ?? 0), 0) : 0), [textbook]);
  const badges = ach ? ach.badges.filter((b) => b.earned).length : null;

  // 小灯问候
  const name = displayName(user);
  const [caption, setCaption] = useState<string | null>(null);
  const greeted = useRef(false);
  useEffect(() => {
    if (greeted.current || !textbook) return;
    greeted.current = true;
    const hi = `${greet()}${name ? `，${name}` : ""}！`;
    const text =
      cont && !cont.allDone
        ? `${hi}今天接着闯「${cont.unit.title}」吧，下一关是${cont.lesson.number}「${cont.lesson.title}」。`
        : cont
          ? `${hi}这本书的关卡你都闯过啦！去地图上挑一关再玩玩。有问题按住黄色按钮说，或者直接打字问我。`
          : `${hi}想学什么，按住黄色按钮说，或者直接打字问我。`;
    setCaption(text);
    void say(text, { profileId });
  }, [textbook, cont, name, profileId]);
  useEffect(() => () => stopVoice(), []);

  const { call, start, close, blocked } = useLampCall(freeCallSession);
  const ask = () => void start().then((err) => err && setCaption(err));
  // 打字问小灯：和通话同一个按学段复用的自由提问会话
  const askLamp = useAskLamp(freeCallSession);
  const examples = useLearning((s) => s.profile?.examples);

  const [menu, setMenu] = useState(false);
  const stage = stageOf(stageId, catalog);
  const tbLabel = textbook ? [textbook.short, shortVolume(textbook.volume)].filter(Boolean).join(" ") : "";

  const go = (href: string) => {
    stopVoice();
    router.push(href);
  };
  const goCont = () => {
    if (cont && !cont.allDone) go(lessonHref(cont.lesson.topics[0].id, { textbookId, lessonId: cont.lesson.id }));
    else go("/course");
  };
  /** 推荐 / 复习的知识点 → 本册里映射到它的第一课（找不到就只带知识点） */
  const goTopic = (topicId: string) => {
    const hit = findLesson(textbook, { topicId });
    go(lessonHref(topicId, { textbookId, lessonId: hit?.lesson.id ?? null }));
  };

  const signText = !textbook
    ? { small: "", big: "正在打开你的教材…", btn: null }
    : cont && !cont.allDone
      ? { small: `继续闯关 · ${cont.unit.number} ${cont.unit.title}`, big: `${cont.lesson.number} ${cont.lesson.title}`.trim(), btn: "出发！" }
      : cont
        ? { small: "全部过关啦", big: teen ? "这本书的关卡都完成了" : "这本书的关卡都闯过啦！", btn: "回地图看看" }
        : { small: "闯关地图", big: teen ? "从地图里挑一课开始" : "去地图挑一关吧！", btn: "出发！" };
  const achSub = ach ? `${badges} 枚徽章 · 连续 ${ach.streak_days} 天` : "星星、贴纸和徽章";

  const lamp = (
    <LampGuide
      teen={teen}
      caption={caption}
      onCaptionClose={() => setCaption(null)}
      onLampClick={ask}
      onAsk={blocked ? undefined : ask}
      onType={askLamp.ask}
      className="g-hx-lamp"
    />
  );

  const sign = (
    <button type="button" className="g-hx-obj g-hx-sign" style={boxStyle(L.sign)} onClick={goCont} disabled={!textbook} aria-label={`${signText.small} ${signText.big}`}>
      {signText.small && <small>{signText.small}</small>}
      <b>{signText.big}</b>
      {signText.btn && <span className={cn("g-btn", !teen && !portrait && "lg", portrait && "sm")}>{signText.btn}</span>}
    </button>
  );

  const notes = (
    <>
      <NoteCard
        tone="sun"
        teen={teen}
        title="推荐下一课"
        icon="star"
        items={rec?.next}
        loading={!rec && !recFailed}
        empty={teen ? "推荐路径都走完了，去地图挑一课继续。" : "都学得差不多啦，去地图挑一关吧！"}
        onGo={goTopic}
      />
      <NoteCard
        tone="sky"
        teen={teen}
        title="该复习了"
        icon="book"
        items={rec?.review}
        loading={!rec && !recFailed}
        empty={teen ? "暂时没有需要复习的内容，保持住。" : "暂时没有要复习的，真棒！"}
        onGo={goTopic}
      />
    </>
  );

  return (
    <GameRoot gameStyle={gameStyle} className="g-hx">
      {portrait ? (
        <div className="g-hm">
          <div className="g-hm-hero">
            {/* 插画按高度铺满、横向只露一段（--f = 对准的横向百分比，同 object-position），告示牌上照样写字 */}
            <div className="g-hm-stage g-hx-stage" style={{ "--f": L.mobileFocus, "--g-aspect": L.aspect } as CSSProperties}>
              {/* eslint-disable-next-line @next/next/no-img-element -- 首页插画（public/game） */}
              <img src={L.image} alt="" draggable={false} />
              {sign}
            </div>
            {lamp}
          </div>
          <div className="g-hm-list">
            <div className="g-hm-row">
              <MobileTile icon="map" title="闯关地图" sub={tbLabel || "一课一关"} teen={teen} onClick={() => go("/course")} />
              <MobileTile icon="planet" title="知识星图" sub="知识连成网" teen={teen} onClick={() => go("/graph")} />
              <MobileTile icon="trophy" title="我的成就" sub={achSub} teen={teen} onClick={() => go("/progress")} />
            </div>
            <div className="g-hm-notes">{notes}</div>
          </div>
        </div>
      ) : (
        <HomeStage L={L} teen={teen}>
          {/* ① 大告示牌 / 发光屏：继续闯关 */}
          {sign}
          {/* ② 地图：闯关地图 */}
          <button type="button" className="g-hx-obj g-hx-map" style={boxStyle(L.map)} onClick={() => go("/course")} aria-label="闯关地图">
            <span className="g-hx-tag">
              <b>闯关地图</b>
              {tbLabel && <small>{tbLabel}</small>}
            </span>
          </button>
          {/* ③ 望远镜：知识星图 */}
          <button type="button" className="g-hx-obj g-hx-scope" style={boxStyle(L.telescope)} onClick={() => go("/graph")} aria-label="知识星图">
            <span className="g-hx-tag">
              <b>知识星图</b>
              <small>看看知识连成什么样</small>
            </span>
          </button>
          {/* ④ 奖杯柜：我的成就（铭牌上写字） */}
          <button type="button" className="g-hx-obj g-hx-cabinet" style={boxStyle(unionBox(L.cabinet, L.plaque))} onClick={() => go("/progress")} aria-label={`我的成就：${achSub}`} />
          <div className="g-hx-plaque" style={boxStyle(L.plaque)} aria-hidden>
            <b>我的成就</b>
            <small>{achSub}</small>
          </div>
          {/* ⑤ 布告栏：推荐下一课 / 该复习了 */}
          <div className="g-hx-cork" style={boxStyle(L.cork)}>
            {notes}
          </div>
          {/* ⑥ 小灯站在空地上 */}
          <div className="g-hx-lampbox" style={{ left: `${L.lamp.x}%`, bottom: `${100 - L.lamp.y}%` }}>
            {lamp}
          </div>
        </HomeStage>
      )}

      <Hud>
        <div style={{ position: "relative" }}>
          <button type="button" className="g-avatar" onClick={() => setMenu((m) => !m)} aria-haspopup="menu" aria-expanded={menu} aria-label="我的账号">
            {(name || "?").slice(0, 1)}
          </button>
          {menu && (
            <div className="g-menu" role="menu">
              <div className="who">
                <b>{name || "同学"}</b>
                {[stage?.name, tbLabel].filter(Boolean).join(" · ")}
              </div>
              <button
                type="button"
                role="menuitem"
                onClick={() => {
                  setMenu(false);
                  openPanel("popover");
                }}
              >
                换学段 / 教材
              </button>
              <Link href="/report" role="menuitem" onClick={() => setMenu(false)}>
                学习报告
              </Link>
              <button
                type="button"
                role="menuitem"
                onClick={() => {
                  setMenu(false);
                  void logout().then(() => window.location.assign("/login"));
                }}
              >
                退出登录
              </button>
            </div>
          )}
        </div>
        <div className="g-hud-mid" />
        {ach && ach.streak_days > 0 && (
          <div className={cn("g-pill")} aria-label={`连续学习 ${ach.streak_days} 天`}>
            <span aria-hidden style={{ fontSize: 26 }}>🔥</span>
            {ach.streak_days}
          </div>
        )}
        <StarPill value={stars} />
      </Hud>

      <AskScreen ctl={askLamp} teen={teen} suggestions={examples?.slice(0, 4)} history />
      <CallSheet call={call} onClose={close} />
      {menu && <div className="g-mask" style={{ background: "transparent", backdropFilter: "none", zIndex: 15 }} onClick={() => setMenu(false)} />}
    </GameRoot>
  );
}

/** 插画舞台：cover 铺满（同 .g-stage），子元素按插画百分比定位；容器查询单位 cqw 让物件上的字跟着插画缩放 */
function HomeStage({ L, teen, children }: { L: HomeLayout; teen: boolean; children: React.ReactNode }) {
  return (
    <div className={cn("g-stage g-hx-stage", teen && "teen")} style={{ "--g-aspect": L.aspect } as CSSProperties}>
      {/* eslint-disable-next-line @next/next/no-img-element -- 首页插画（public/game） */}
      <img className="g-bg" src={L.image} alt="" draggable={false} />
      {children}
    </div>
  );
}

function NoteCard({
  tone,
  teen,
  title,
  icon,
  items,
  loading,
  empty,
  onGo,
}: {
  tone: "sun" | "sky";
  teen: boolean;
  title: string;
  icon: string;
  items?: RecommendItem[];
  loading: boolean;
  empty: string;
  onGo: (topicId: string) => void;
}) {
  const list = (items ?? []).slice(0, 3);
  return (
    <div className={cn("g-hx-note", tone)}>
      <i className="pin" aria-hidden />
      <h3>
        <EntryIcon name={icon} teen={teen} />
        {title}
      </h3>
      {loading ? (
        <p className="empty">小灯正在想…</p>
      ) : list.length === 0 ? (
        <p className="empty">{empty}</p>
      ) : (
        list.map((it) => (
          <button key={it.topic_id} type="button" onClick={() => onGo(it.topic_id)} title={it.reason}>
            <b>{it.title}</b>
            <small>{it.reason}</small>
          </button>
        ))
      )}
    </div>
  );
}

function MobileTile({ icon, title, sub, teen, onClick }: { icon: string; title: string; sub: string; teen: boolean; onClick: () => void }) {
  return (
    <button type="button" className="g-hm-tile" onClick={onClick}>
      <span className="ic">
        <EntryIcon name={icon} teen={teen} />
      </span>
      <b>{title}</b>
      <small>{sub}</small>
    </button>
  );
}
