"use client";

// 首页（K12，profile.scene_style 有值）："小灯的家"（施工-游戏 §4.2）。
// 背景：当前单元的地图插画（柔光遮罩），拿不到就画通用风景（以后换成专门的插画）。
// 顶栏：头像（菜单：换学段 / 教材、学习报告、退出）、星星总数、连续天数。
// 中间：小灯 + 问候字幕（"按住问小灯" = 实时通话，用一个自由提问会话）。
// 入口：继续闯关大卡（第一个没过关的已收录课）/ 闯关地图 / 知识星图 / 我的成就 / 问小灯；
// 下面两块告示牌：推荐下一课、该复习了（/api/learner/recommend）。

import { useEffect, useMemo, useRef, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { api, type LearnerAchievements, type LearnerRecommend } from "@/lib/api";
import { gameApi, lessonPassed, normalizeMap, type SceneStyle } from "@/lib/game";
import { lessonHref } from "@/lib/lesson";
import { say, stopVoice } from "@/lib/voice";
import { useAuth } from "@/store/auth";
import { shortVolume, stageOf, useCatalog } from "@/store/catalog";
import { useCourse } from "@/store/course";
import { learningKey, useLearning } from "@/store/learning";
import { displayName } from "@/components/shell/account-menu";
import { GameRoot, Scenery } from "./stage";
import { Hud, StarPill } from "./hud";
import { EntryIcon } from "./icons";
import { CallSheet, LampGuide, freeCallSession, useLampCall } from "./lamp-guide";
import { cn } from "@/lib/utils";

function greet(d = new Date()) {
  const h = d.getHours();
  return h < 5 ? "晚上好" : h < 11 ? "早上好" : h < 13 ? "中午好" : h < 18 ? "下午好" : "晚上好";
}

export function GameHome({ gameStyle }: { gameStyle: SceneStyle }) {
  const router = useRouter();
  const teen = gameStyle === "teen";
  const user = useAuth((s) => s.user);
  const logout = useAuth((s) => s.logout);
  const textbook = useCourse((s) => s.textbook);
  const loadTextbook = useCourse((s) => s.loadTextbook);
  const key = useLearning((s) => (s.ready ? learningKey(s) : null));
  const packId = useLearning((s) => s.packId);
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
      .catch(() => undefined);
    return () => {
      alive = false;
    };
  }, [key]);

  // 继续闯关：第一个没过关的已收录课
  const cont = useMemo(() => {
    if (!textbook) return null;
    for (const unit of textbook.units) {
      for (const lesson of unit.lessons) if (lesson.topics.length && !lessonPassed(lesson)) return { unit, lesson };
    }
    const unit = textbook.units.find((u) => u.lessons.some((l) => l.topics.length));
    const lesson = unit?.lessons.find((l) => l.topics.length);
    return unit && lesson ? { unit, lesson } : null;
  }, [textbook]);
  const stars = useMemo(() => (textbook ? textbook.units.reduce((n, u) => n + (u.stars ?? 0), 0) : 0), [textbook]);

  // 背景：当前单元的地图插画
  const [bg, setBg] = useState<string | null>(null);
  useEffect(() => {
    if (!packId || !textbookId || !cont) return;
    let alive = true;
    gameApi
      .unitMap(packId, textbookId, cont.unit.id)
      .then((raw) => alive && setBg(normalizeMap(raw, gameStyle).image_url))
      .catch(() => undefined);
    return () => {
      alive = false;
    };
  }, [packId, textbookId, cont, gameStyle]);

  // 小灯问候
  const name = displayName(user);
  const [caption, setCaption] = useState<string | null>(null);
  const greeted = useRef(false);
  useEffect(() => {
    if (greeted.current || !textbook) return;
    greeted.current = true;
    const text = cont
      ? `${greet()}${name ? `，${name}` : ""}！今天接着闯「${cont.unit.title}」吧，下一关是${cont.lesson.number}「${cont.lesson.title}」。`
      : `${greet()}${name ? `，${name}` : ""}！想学什么，就按住黄色按钮问我。`;
    setCaption(text);
    void say(text, { profileId });
  }, [textbook, cont, name, profileId]);
  useEffect(() => () => stopVoice(), []);

  const { call, start, close, blocked } = useLampCall(freeCallSession);
  const ask = () => void start().then((err) => err && setCaption(err));

  const [menu, setMenu] = useState(false);
  const stage = stageOf(stageId, catalog);
  const tbLabel = textbook ? [textbook.short, shortVolume(textbook.volume)].filter(Boolean).join(" ") : "";

  const go = (href: string) => {
    stopVoice();
    router.push(href);
  };

  return (
    <GameRoot gameStyle={gameStyle}>
      {bg ? (
        <div style={{ position: "absolute", inset: 0 }}>
          {/* eslint-disable-next-line @next/next/no-img-element -- 课程包插画 */}
          <img src={bg} alt="" style={{ width: "100%", height: "100%", objectFit: "cover", filter: teen ? "brightness(.55) saturate(.9)" : "saturate(1.05)" }} />
          <div style={{ position: "absolute", inset: 0, background: teen ? "rgba(10,18,28,.35)" : "linear-gradient(rgba(255,248,234,.15), rgba(255,248,234,.45))" }} />
        </div>
      ) : (
        <Scenery gameStyle={gameStyle} />
      )}

      <div className="g-home">
        <div className="g-home-wrap">
          <div className="g-home-hero">
            <LampGuide teen={teen} caption={caption} onLampClick={ask} onAsk={blocked ? undefined : ask} className="g-home-lamp" />
          </div>

          <div className="g-home-grid">
            {cont ? (
              <button type="button" className="g-tile big" onClick={() => go(lessonHref(cont.lesson.topics[0].id, { textbookId, lessonId: cont.lesson.id }))}>
                <span className="ic">
                  <EntryIcon name="star" teen={teen} />
                </span>
                <small>
                  继续闯关 · {cont.unit.number} {cont.unit.title}
                </small>
                <span className="lesson">
                  {cont.lesson.number} {cont.lesson.title}
                </span>
                <span style={{ marginTop: "auto" }}>
                  <span className="g-btn lg">出发！</span>
                </span>
              </button>
            ) : (
              <div className="g-tile big">
                <b>正在打开你的教材…</b>
              </div>
            )}
            <Tile href="/course" icon="map" tone="grass" title="闯关地图" sub={tbLabel || "一课一关"} teen={teen} onGo={go} />
            <Tile href="/graph" icon="planet" tone="berry" title="知识星图" sub="看看学过的知识连成什么样" teen={teen} onGo={go} />
            <Tile href="/progress" icon="trophy" tone="sun" title="我的成就" sub={ach ? `${ach.badges.filter((b) => b.earned).length} 枚徽章 · 连续 ${ach.streak_days} 天` : "星星、贴纸和徽章"} teen={teen} onGo={go} />
            <button type="button" className="g-tile coral" onClick={ask}>
              <span className="ic">
                <EntryIcon name="mic" teen={teen} />
              </span>
              <b>问小灯</b>
              <small>{blocked ?? "直接说话，小灯用声音回答"}</small>
            </button>
          </div>

          {rec && (rec.next.length > 0 || rec.review.length > 0) && (
            <div className="g-board">
              <Notice title="推荐下一课" icon="star" items={rec.next} onGo={go} teen={teen} />
              <Notice title="该复习了" icon="book" items={rec.review} onGo={go} teen={teen} empty="暂时没有要复习的，真棒！" />
            </div>
          )}
        </div>
      </div>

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
        <StarPill value={stars || ach?.stars_total || 0} />
      </Hud>

      <CallSheet call={call} onClose={close} />
      {menu && <div className="g-mask" style={{ background: "transparent", backdropFilter: "none", zIndex: 15 }} onClick={() => setMenu(false)} />}
    </GameRoot>
  );
}

function Tile({ href, icon, tone, title, sub, teen, onGo }: { href: string; icon: string; tone: string; title: string; sub: string; teen: boolean; onGo: (h: string) => void }) {
  return (
    <button type="button" className={cn("g-tile", tone)} onClick={() => onGo(href)}>
      <span className="ic">
        <EntryIcon name={icon} teen={teen} />
      </span>
      <b>{title}</b>
      <small>{sub}</small>
    </button>
  );
}

function Notice({
  title,
  icon,
  items,
  onGo,
  teen,
  empty,
}: {
  title: string;
  icon: string;
  items: { topic_id: string; title: string; reason: string }[];
  onGo: (h: string) => void;
  teen: boolean;
  empty?: string;
}) {
  return (
    <div className="g-notice">
      <div>
        <h3>
          <EntryIcon name={icon} teen={teen} className="" />
          {title}
        </h3>
        {items.length === 0 && <p style={{ margin: "6px", fontWeight: 700 }}>{empty}</p>}
        {items.slice(0, 3).map((it) => (
          <button key={it.topic_id} type="button" onClick={() => onGo(lessonHref(it.topic_id))}>
            {it.title}
            <small>{it.reason}</small>
          </button>
        ))}
      </div>
    </div>
  );
}
