// 课程目录（学生端首页 / 课程 / 节页 / 进度共用）：GET /api/pack/syllabus/<profile> + GET /api/learner/map。
// syllabus 的节对象带 open（老师是否开放；没有这个字段 = 开放）；map 带每节掌握度 / 状态 / 最近一次学习。
// 两份都只拉一次，学习记录变了（练习完成、编程提交）由调用方 loadMap(true) 刷新。

import { create } from "zustand";
import { api, type Chapter, type LearnerMap, type MapTopic, type Topic } from "@/lib/api";
import { useProfile } from "@/store/profile";

interface CourseState {
  chapters: Chapter[] | null;
  map: LearnerMap | null;
  error: string | null;
  load: (force?: boolean) => Promise<Chapter[] | null>;
  loadMap: (force?: boolean) => Promise<LearnerMap | null>;
}

let syllabusSeq = 0;
let mapSeq = 0;
let syllabusLoading: Promise<Chapter[] | null> | null = null;
let mapLoading: Promise<LearnerMap | null> | null = null;

/** 当前 profile id；课程包正在被别处加载时等它加载完（load() 在加载中会直接返回 null，不能只 await 它） */
async function profileId(): Promise<string | null> {
  const st = useProfile.getState();
  if (st.profileId) return st.profileId;
  if (!st.loading) await st.load();
  if (useProfile.getState().loading) {
    await new Promise<void>((resolve) => {
      const off = useProfile.subscribe((s) => {
        if (!s.loading) {
          off();
          resolve();
        }
      });
    });
  }
  return useProfile.getState().profileId;
}

export const useCourse = create<CourseState>((set, get) => ({
  chapters: null,
  map: null,
  error: null,

  async load(force) {
    if (!force && get().chapters) return get().chapters;
    if (!force && syllabusLoading) return syllabusLoading;
    const my = ++syllabusSeq;
    syllabusLoading = (async () => {
      try {
        const pid = await profileId();
        if (!pid) return null;
        const chapters = await api.syllabus(pid);
        if (my === syllabusSeq) set({ chapters, error: null });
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
    if (!force && get().map) return get().map;
    if (!force && mapLoading) return mapLoading;
    const my = ++mapSeq;
    mapLoading = (async () => {
      try {
        const pid = await profileId();
        if (!pid) return null;
        const map = await api.getLessonMap(pid);
        if (my === mapSeq) set({ map });
        return map;
      } catch {
        return null; // 学习地图拿不到：页面只是少了掌握度
      } finally {
        if (my === mapSeq) mapLoading = null;
      }
    })();
    return mapLoading;
  },
}));

/** 老师是否开放了这一节（没有 open 字段 = 开放） */
export const isOpen = (t: Pick<Topic, "open">) => t.open !== false;

/** 章号：syllabus 的 number，没有就按位置 */
export const chapterNo = (ch: Chapter, i: number) => ch.number ?? ch.index ?? i + 1;

/** 全书节表（按书序），带所在章 */
export function flatTopics(chapters: Chapter[] | null): { topic: Topic; chapter: Chapter; chapterNo: number }[] {
  if (!chapters) return [];
  return chapters.flatMap((ch, i) => ch.topics.map((topic) => ({ topic, chapter: ch, chapterNo: chapterNo(ch, i) })));
}

/** map 里某节的学习情况（没有 map 时为 null） */
export function mapTopic(map: LearnerMap | null, topicId: string): MapTopic | null {
  if (!map) return null;
  for (const ch of map.chapters) {
    const t = ch.topics.find((x) => x.id === topicId);
    if (t) return t;
  }
  return null;
}

export const MASTERED = 0.6; // 与后端 learner.service.MASTERED 一致
