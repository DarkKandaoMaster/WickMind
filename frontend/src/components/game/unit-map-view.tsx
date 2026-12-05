"use client";

// /course（K12，profile.scene_style 有值）：单元闯关地图（施工-游戏 §1"闯关地图"）。
// 一本教材一个单元一张地图，一课一关。数据：
//   教材与每课进度：store/course.ts 的 textbook（/api/learner/textbook，课带 mastery / status / stars）；
//   地图：GET /api/pack/{pack}/textbooks/{tb}/units/{unit}/map（关卡坐标 / 插画 / 宝箱）；没有配置 → genericMap（默认小路 + CSS 风景）。
// ?unit=<单元 id> 选单元（缺省 = 第一个还有没闯过的关卡的单元）；顶栏：回家、上一单元 / 单元彩带（点开下拉选单元）/ 下一单元、星星计数。
// 关卡：已过 / 当前（第一个没过的已收录课）/ 未解锁（当前之后的；只是提示，点一次小灯说"先完成上一关"，再点就进）/ 暂未收录（开自由提问）。
// 小灯站在右下角：地图配置有 intro 就说它，否则按当前关卡说一句引导。

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import type { Textbook, TextbookUnit } from "@/lib/api";
import { gameApi, genericMap, lessonPassed, lessonStars, normalizeMap, type SceneStyle, type UnitMap } from "@/lib/game";
import { lessonHref, openFreeLesson } from "@/lib/lesson";
import { say, stopVoice } from "@/lib/voice";
import { useCourse } from "@/store/course";
import { shortVolume } from "@/store/catalog";
import { useLearning } from "@/store/learning";
import { GameRoot, Scenery } from "./stage";
import { Hud, Ribbon, RoundButton, StarPill } from "./hud";
import { BackIcon, HomeIcon, NextIcon } from "./icons";
import { LevelMap, type LevelView } from "./level-map";
import { CallSheet, LampGuide, freeCallSession, useLampCall } from "./lamp-guide";
import { AskScreen, useAskLamp } from "./ask-screen";
import { cn } from "@/lib/utils";

const mapCache = new Map<string, UnitMap | null>();

/** 当前单元：地址里的，否则第一个还有没闯过的已收录课的单元，否则第一个 */
function pickUnit(tb: Textbook, unitId: string | null): TextbookUnit | null {
  const hit = unitId ? tb.units.find((u) => u.id === unitId) : null;
  if (hit) return hit;
  return tb.units.find((u) => u.lessons.some((l) => l.topics.length > 0 && !lessonPassed(l))) ?? tb.units[0] ?? null;
}

export function UnitMapView({ gameStyle }: { gameStyle: SceneStyle }) {
  const router = useRouter();
  const unitParam = useSearchParams().get("unit");
  const textbook = useCourse((s) => s.textbook);
  const textbookError = useCourse((s) => s.textbookError);
  const loadTextbook = useCourse((s) => s.loadTextbook);
  const packId = useLearning((s) => s.packId);
  const textbookId = useLearning((s) => s.textbookId);
  const profileId = useLearning((s) => s.profileId);
  const teen = gameStyle === "teen";

  useEffect(() => {
    void loadTextbook(true);
  }, [loadTextbook]);

  const unit = useMemo(() => (textbook ? pickUnit(textbook, unitParam) : null), [textbook, unitParam]);
  const unitIdx = textbook && unit ? textbook.units.indexOf(unit) : -1;

  // 地图配置
  const key = packId && textbookId && unit ? `${packId}/${textbookId}/${unit.id}` : null;
  const [mapState, setMapState] = useState<{ key: string; map: UnitMap | null } | null>(null);
  useEffect(() => {
    if (!key || !packId || !textbookId || !unit) return;
    if (mapCache.has(key)) {
      setMapState({ key, map: mapCache.get(key) ?? null });
      return;
    }
    let alive = true;
    gameApi
      .unitMap(packId, textbookId, unit.id)
      .then((raw) => normalizeMap(raw, gameStyle))
      .catch(() => null)
      .then((m) => {
        mapCache.set(key, m);
        if (alive) setMapState({ key, map: m });
      });
    return () => {
      alive = false;
    };
  }, [key, packId, textbookId, unit, gameStyle]);

  const map: UnitMap | null = useMemo(() => {
    if (!unit || !mapState || mapState.key !== key) return null;
    return mapState.map && mapState.map.levels.length ? mapState.map : genericMap(unit.lessons, gameStyle);
  }, [unit, mapState, key, gameStyle]);

  // 整本书的"当前关"：第一个没过的已映射课（与首页"继续闯关"同一口径）；它不在本单元时，本单元没过的关都画成未解锁
  const globalCur = useMemo(
    () => textbook?.units.flatMap((u) => u.lessons).find((l) => l.topics.length > 0 && !lessonPassed(l)) ?? null,
    [textbook],
  );

  // 关卡状态
  const levels: LevelView[] = useMemo(() => {
    if (!map || !unit) return [];
    const views = map.levels.map((level) => {
      const lesson = unit.lessons.find((l) => l.id === level.lesson_id);
      const mapped = lesson ? lesson.topics.length > 0 : level.mapped;
      const stars = typeof level.stars === "number" ? level.stars : lessonStars(lesson);
      return {
        level: { ...level, number: level.number || lesson?.number || "", title: level.title || lesson?.title || "", mapped },
        stars,
        passed: mapped && (lesson ? lessonPassed(lesson) : stars > 0),
      };
    });
    const cur = globalCur ? views.findIndex((v) => v.level.lesson_id === globalCur.id && v.level.mapped && !v.passed) : -1;
    return views.map((v, i) => ({
      level: v.level,
      stars: v.stars,
      state: !v.level.mapped ? "unmapped" : v.passed ? "passed" : i === cur ? "current" : "locked",
    }));
  }, [map, unit, globalCur]);

  const mappedCount = levels.filter((v) => v.level.mapped).length;
  const starsGot = typeof unit?.stars === "number" ? unit.stars : levels.reduce((n, v) => n + (v.level.mapped ? v.stars : 0), 0);
  const starsTotal = typeof unit?.stars_max === "number" ? unit.stars_max : mappedCount * 3;
  const current = levels.find((v) => v.state === "current") ?? null;

  // 小灯的话
  const [caption, setCaption] = useState<string | null>(null);
  const [confirmId, setConfirmId] = useState<string | null>(null);
  const spokenFor = useRef<string | null>(null);
  const speak = useCallback(
    (text: string, voiceUrl?: string | null) => {
      setCaption(text);
      void say(text, { voiceUrl, profileId });
    },
    [profileId],
  );
  useEffect(() => {
    if (!map || !unit || spokenFor.current === key) return;
    spokenFor.current = key;
    setConfirmId(null);
    const intro = map.intro?.text;
    const text =
      intro ??
      (current
        ? `欢迎来到「${unit.title}」！下一关是${current.level.number}「${current.level.title}」，点闪闪的那一关出发吧！`
        : !mappedCount
          ? `「${unit.title}」的关卡还在准备中，先去别的单元看看吧。`
          : levels.every((v) => v.state !== "locked")
            ? `「${unit.title}」的关卡都闯过啦！想再玩哪一关都可以。`
            : `欢迎来到「${unit.title}」！${globalCur ? `你现在闯到${globalCur.number}「${globalCur.title}」，` : ""}想先来这里看看也可以。`);
    speak(text, map.intro?.voice_url);
  }, [map, unit, key, current, mappedCount, levels, globalCur, speak]);
  useEffect(() => () => stopVoice(), []);
  // 小灯的字幕气泡在右下角，会挡住那边关卡的名牌和星星：说完过一会儿自动收起（点小灯 / 关卡会再说）
  useEffect(() => {
    if (!caption) return;
    const t = window.setTimeout(() => setCaption(null), Math.max(9000, caption.length * 300));
    return () => window.clearTimeout(t);
  }, [caption]);

  const { call, start, close, blocked } = useLampCall(freeCallSession);
  // 打字问小灯：和通话同一个按学段复用的自由提问会话（同首页）
  const askLamp = useAskLamp(freeCallSession);
  const examples = useLearning((s) => s.profile?.examples);

  const goUnit = (id: string) => {
    setMenu(false);
    router.replace(`/course?unit=${encodeURIComponent(id)}`, { scroll: false });
  };
  const [menu, setMenu] = useState(false);

  const enter = (v: LevelView) => {
    const lesson = unit?.lessons.find((l) => l.id === v.level.lesson_id);
    if (!lesson) return;
    if (v.state === "unmapped") {
      void openFreeLesson(router, { textbookId, lessonId: lesson.id, title: lesson.title });
      return;
    }
    if (v.state === "locked" && confirmId !== lesson.id) {
      setConfirmId(lesson.id);
      const prev = current
        ? `${current.level.number}「${current.level.title}」`
        : globalCur
          ? `${globalCur.number}「${globalCur.title}」`
          : "上一关";
      speak(`先完成${prev}再来这一关吧～想先看看也可以，再点一次就进去。`);
      return;
    }
    stopVoice();
    router.push(lessonHref(lesson.topics[0].id, { textbookId, lessonId: lesson.id }));
  };

  if (!textbook || !unit) {
    return (
      <GameRoot gameStyle={gameStyle}>
        <Scenery gameStyle={gameStyle} />
        <div className="g-toast" role="status">
          {textbookError ? `闯关地图没加载出来：${textbookError}` : "正在打开闯关地图…"}
        </div>
      </GameRoot>
    );
  }

  const units = textbook.units;
  const tbLabel = [textbook.short, shortVolume(textbook.volume), textbook.title !== textbook.volume ? textbook.title : ""].filter(Boolean).join(" · ");

  return (
    <GameRoot gameStyle={gameStyle}>
      {map ? (
        <LevelMap map={map} gameStyle={gameStyle} levels={levels} confirmId={confirmId} starsGot={starsGot} starsTotal={starsTotal} onLevel={enter} />
      ) : (
        <Scenery gameStyle={gameStyle} />
      )}

      <Hud>
        <RoundButton label="回到小灯的家" onClick={() => router.push("/")}>
          <HomeIcon />
        </RoundButton>
        <div className="g-hud-mid" style={{ position: "relative" }}>
          <RoundButton label="上一单元" small disabled={unitIdx <= 0} onClick={() => unitIdx > 0 && goUnit(units[unitIdx - 1].id)}>
            <BackIcon />
          </RoundButton>
          <Ribbon title={unit.title} sub={`${unit.number} · ${tbLabel}`} onClick={() => setMenu((m) => !m)} expanded={menu} />
          <RoundButton label="下一单元" small disabled={unitIdx < 0 || unitIdx >= units.length - 1} onClick={() => unitIdx < units.length - 1 && goUnit(units[unitIdx + 1].id)}>
            <NextIcon />
          </RoundButton>
          {menu && (
            <div className="g-unit-menu" role="menu">
              {units.map((u) => {
                const got = u.stars ?? u.lessons.reduce((n, l) => n + (l.topics.length ? lessonStars(l) : 0), 0);
                const tot = u.stars_max ?? u.lessons.filter((l) => l.topics.length).length * 3;
                return (
                  <button key={u.id} type="button" role="menuitem" aria-current={u.id === unit.id} onClick={() => goUnit(u.id)}>
                    <span>
                      {u.number} {u.title}
                    </span>
                    <small>{tot ? `★ ${got}/${tot}` : "暂未收录"}</small>
                  </button>
                );
              })}
            </div>
          )}
        </div>
        <StarPill value={starsGot} total={starsTotal || null} />
      </Hud>

      <LampGuide
        teen={teen}
        right
        className="g-map-lamp"
        caption={caption}
        onCaptionClose={() => setCaption(null)}
        onLampClick={() => {
          if (blocked) speak(blocked);
          else void start().then((err) => err && speak(err));
        }}
        onType={askLamp.ask}
      />
      <AskScreen ctl={askLamp} teen={teen} suggestions={examples?.slice(0, 4)} history />
      <CallSheet call={call} onClose={close} />
      {menu && <div className={cn("g-mask")} style={{ background: "transparent", backdropFilter: "none", zIndex: 15 }} onClick={() => setMenu(false)} />}
    </GameRoot>
  );
}
