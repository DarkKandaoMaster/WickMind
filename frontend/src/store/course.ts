// 课程目录（首页 / 目录 / 节页 / 进度共用），按当前学习上下文 pack/profile/textbook 缓存：
// - chapters：GET /api/pack/syllabus/<profile>?pack_id=（知识点树，已按学段裁剪；节带 profiles / depth / resources / optional）
// - map：GET /api/learner/map?pack_id=&profile_id=（每个知识点的掌握度 / 状态 / 最近一次学习）
// - textbook：GET /api/learner/textbook（教材目录 + 每课掌握度 / 状态）；接口还没有时退回 GET /api/pack/{pack}/textbooks/{tb}
//   （不带进度，进度由前端按 map 算），再不行就由 syllabus 拼一本"章 = 单元、节 = 课"的目录。
// store/learning.ts 的 key 变了（换学段 / 教材）就作废全部缓存，之前拉过的东西自动重拉，页面不用自己盯着。
// 学习记录变了（练习完成、编程提交）由调用方 loadMap(true) / loadTextbook(true) 刷新。

import { create } from "zustand";
import { api, type Chapter, type LearnerMap, type LessonStatus, type MapTopic, type Textbook, type TextbookLesson, type Topic } from "@/lib/api";
import { learningKey, useLearning } from "@/store/learning";

interface CourseState {
  /** 当前缓存属于哪个 pack/profile/textbook */
  key: string | null;
  chapters: Chapter[] | null;
  map: LearnerMap | null;
  textbook: Textbook | null;
  /** textbook 是否带后端算好的每课掌握度（false = 前端按 map 推算） */
  textbookHasProgress: boolean;
  error: string | null;
  textbookError: string | null;
  load: (force?: boolean) => Promise<Chapter[] | null>;
  loadMap: (force?: boolean) => Promise<LearnerMap | null>;
  loadTextbook: (force?: boolean) => Promise<Textbook | null>;
  /** 清空缓存（换学段 / 教材时由订阅自动调用） */
  reset: () => void;
}

let syllabusSeq = 0;
let mapSeq = 0;
let textbookSeq = 0;
let syllabusLoading: Promise<Chapter[] | null> | null = null;
let mapLoading: Promise<LearnerMap | null> | null = null;
let textbookLoading: Promise<Textbook | null> | null = null;
/** 页面要过哪几份数据（换学段 / 教材后照这个重拉） */
const wanted = { chapters: false, map: false, textbook: false };

/** 等学习上下文确定，返回 pack / profile / textbook 与缓存键 */
async function context() {
  await useLearning.getState().load();
  const { packId, profileId, textbookId } = useLearning.getState();
  return { packId, profileId, textbookId, key: learningKey({ packId, profileId, textbookId }) };
}

export const useCourse = create<CourseState>((set, get) => ({
  key: null,
  chapters: null,
  map: null,
  textbook: null,
  textbookHasProgress: false,
  error: null,
  textbookError: null,

  reset() {
    syllabusSeq++;
    mapSeq++;
    textbookSeq++;
    syllabusLoading = mapLoading = textbookLoading = null;
    set({ key: null, chapters: null, map: null, textbook: null, textbookHasProgress: false, error: null, textbookError: null });
  },

  async load(force) {
    wanted.chapters = true;
    if (!force && get().chapters) return get().chapters;
    if (!force && syllabusLoading) return syllabusLoading;
    const my = ++syllabusSeq;
    syllabusLoading = (async () => {
      try {
        const c = await context();
        if (!c.profileId) return null;
        const chapters = await api.syllabus(c.profileId, c.packId);
        if (my === syllabusSeq) set({ chapters, key: c.key, error: null });
        return chapters;
      } catch (e) {
        if (my === syllabusSeq) set({ error: (e as Error).message });
        return null;
      } finally {
        if (my === syllabusSeq) syllabusLoading = null;
      }
    })();
    return syllabusLoading;
  },

  async loadMap(force) {
    wanted.map = true;
    if (!force && get().map) return get().map;
    if (!force && mapLoading) return mapLoading;
    const my = ++mapSeq;
    mapLoading = (async () => {
      try {
        const c = await context();
        if (!c.profileId) return null;
        const map = await api.getLessonMap(c.profileId, c.packId);
        if (my === mapSeq) set({ map, key: c.key });
        return map;
      } catch {
        return null; // 学习地图拿不到：页面只是少了掌握度
      } finally {
        if (my === mapSeq) mapLoading = null;
      }
    })();
    return mapLoading;
  },

  async loadTextbook(force) {
    wanted.textbook = true;
    if (!force && get().textbook) return get().textbook;
    if (!force && textbookLoading) return textbookLoading;
    const my = ++textbookSeq;
    textbookLoading = (async () => {
      try {
        const c = await context();
        if (!c.packId || !c.profileId) return null;
        let tb: Textbook | null = null;
        let progress = false;
        if (c.textbookId) {
          try {
            tb = await api.learnerTextbook({ packId: c.packId, profileId: c.profileId, textbookId: c.textbookId });
            progress = true;
          } catch {
            try {
              tb = await api.textbook(c.packId, c.textbookId);
            } catch {
              tb = null;
            }
          }
        }
        if (!tb) {
          // 教材接口都没有：用知识点树拼一本默认目录（大学数据结构本来也是这样自动生成的）
          const chapters = get().chapters ?? (await get().load());
          const pack = await useLearning.getState().load();
          tb = chapters ? textbookFromSyllabus(chapters, pack?.name ?? "") : null;
        }
        if (my === textbookSeq) set({ textbook: tb, textbookHasProgress: progress, key: c.key, textbookError: tb ? null : "教材目录没加载出来" });
        return tb;
      } catch (e) {
        if (my === textbookSeq) set({ textbookError: (e as Error).message });
        return null;
      } finally {
        if (my === textbookSeq) textbookLoading = null;
      }
    })();
    return textbookLoading;
  },
}));

// 换学段 / 教材：作废缓存；之前拉过哪些就重拉哪些（首页、进度页等不用自己监听）
useLearning.subscribe((s, prev) => {
  if (!s.ready) return;
  const k = learningKey(s);
  if (prev.ready && learningKey(prev) === k) return;
  const st = useCourse.getState();
  if (st.key === k) return;
  st.reset(); // 顺带作废还在路上的旧请求
  if (wanted.chapters) void st.load();
  if (wanted.map) void st.loadMap();
  if (wanted.textbook) void st.loadTextbook();
});

/** 章号：syllabus 的 number，没有就按位置 */
export const chapterNo = (ch: Chapter, i: number) => ch.number ?? ch.index ?? i + 1;

/** 全部知识点（按树序），带所在章 */
export function flatTopics(chapters: Chapter[] | null): { topic: Topic; chapter: Chapter; chapterNo: number }[] {
  if (!chapters) return [];
  return chapters.flatMap((ch, i) => ch.topics.map((topic) => ({ topic, chapter: ch, chapterNo: chapterNo(ch, i) })));
}

/** map 里某知识点的学习情况（没有 map 时为 null） */
export function mapTopic(map: LearnerMap | null, topicId: string): MapTopic | null {
  if (!map) return null;
  for (const ch of map.chapters) {
    const t = ch.topics.find((x) => x.id === topicId);
    if (t) return t;
  }
  return null;
}

export const MASTERED = 0.6; // 与后端 learner.service.MASTERED 一致

/** 一课的掌握度与状态：后端给了就用，否则按 map 里所含知识点平均 */
export function lessonProgress(lesson: TextbookLesson, map: LearnerMap | null): { mastery: number; status: LessonStatus } {
  if (!lesson.topics.length) return { mastery: 0, status: "unmapped" };
  if (typeof lesson.mastery === "number" && lesson.status) return { mastery: lesson.mastery, status: lesson.status };
  const ms = lesson.topics.map((t) => mapTopic(map, t.id));
  const mastery = ms.reduce((n, m) => n + (m?.mastery ?? 0), 0) / ms.length;
  const touched = ms.some((m) => (m?.attempts ?? 0) > 0 || (m?.mastery ?? 0) > 0);
  return { mastery, status: mastery >= MASTERED ? "mastered" : touched ? "learning" : "new" };
}

/** 在教材里找课（lessonId 优先；没有就找第一节映射到 topicId 的课） */
export function findLesson(
  textbook: Textbook | null,
  opts: { lessonId?: string | null; topicId?: string | null },
): { unit: Textbook["units"][number]; lesson: TextbookLesson; unitIndex: number } | null {
  if (!textbook) return null;
  const all = textbook.units.flatMap((unit, unitIndex) => unit.lessons.map((lesson) => ({ unit, lesson, unitIndex })));
  if (opts.lessonId) {
    const hit = all.find((x) => x.lesson.id === opts.lessonId);
    if (hit) return hit;
  }
  if (opts.topicId) return all.find((x) => x.lesson.topics.some((t) => t.id === opts.topicId)) ?? null;
  return null;
}

/** 兜底：知识点树 → 一本"章 = 单元、节 = 课"的目录（教材接口还没有时用） */
export function textbookFromSyllabus(chapters: Chapter[], packName: string): Textbook {
  return {
    id: "",
    series: packName,
    publisher: "",
    short: "教材",
    volume: "",
    title: packName,
    units: chapters.map((ch, i) => ({
      id: ch.id,
      number: `第 ${chapterNo(ch, i)} 章`,
      title: ch.title,
      lessons: ch.topics.map((t) => ({
        id: t.id,
        number: t.number ?? "",
        title: t.title,
        topics: [{ id: t.id, title: t.title }],
        mapped: true,
      })),
    })),
  };
}
