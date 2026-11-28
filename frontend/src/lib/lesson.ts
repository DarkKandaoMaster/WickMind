// 进入某一节：统一去节页 /course/<topicId>?tb=<教材>&lesson=<课>（tb / lesson 只做面包屑；节页自己建 / 取本节的上课会话）。
// 首页、目录、进度、知识图谱、旧的 /chat 页共用。教材里"暂未收录"的课没有知识点 → openFreeLesson()：
// 游戏版去通用场景页 /course/free?tb=&lesson=，大学开一个自由提问会话。

import { useEffect, useState } from "react";
import type { useRouter } from "next/navigation";
import { api } from "@/lib/api";
import { useChat } from "@/store/chat";
import { useLearning } from "@/store/learning";
import { useSessions } from "@/store/sessions";

type Router = ReturnType<typeof useRouter>;

/** 节页地址：带上教材与课（缺省 = 当前教材，课不带） */
export function lessonHref(topicId: string, opts?: { textbookId?: string | null; lessonId?: string | null }): string {
  const tb = opts?.textbookId === undefined ? useLearning.getState().textbookId : opts.textbookId;
  const params = new URLSearchParams();
  if (tb) params.set("tb", tb);
  if (opts?.lessonId) params.set("lesson", opts.lessonId);
  const q = params.toString();
  return `/course/${encodeURIComponent(topicId)}${q ? `?${q}` : ""}`;
}

/** profileId / sessionId 是旧调用方的参数，留着兼容（会话由节页按当前上下文取） */
export async function openLesson(
  router: Router,
  opts: { topicId: string; textbookId?: string | null; lessonId?: string | null; profileId?: string | null; sessionId?: string | null },
): Promise<boolean> {
  router.push(lessonHref(opts.topicId, opts));
  return true;
}

/** 游戏版"暂未收录"的课的通用场景页地址（app/course/free） */
export function freeLessonHref(textbookId: string | null | undefined, lessonId: string): string {
  const params = new URLSearchParams();
  if (textbookId) params.set("tb", textbookId);
  params.set("lesson", lessonId);
  return `/course/free?${params.toString()}`;
}

/**
 * 教材里"暂未收录"的课：
 * - 游戏版（K12，profile.scene_style 有值）→ 通用场景页 /course/free?tb=&lesson=（小灯 + "问问小灯"，会话在那页懒建）；
 * - 大学 → 开一个自由提问会话（带 textbook_id / lesson_id），把课名作为第一句话发给小灯，去 /chat。
 */
export async function openFreeLesson(router: Router, opts: { textbookId?: string | null; lessonId: string; title: string }): Promise<void> {
  const { packId, profileId, textbookId, profile } = useLearning.getState();
  if (profile?.scene_style === "kid" || profile?.scene_style === "teen") {
    router.push(freeLessonHref(opts.textbookId ?? textbookId, opts.lessonId));
    return;
  }
  const s = await api.createSession({
    pack_id: packId,
    profile_id: profileId,
    textbook_id: opts.textbookId ?? textbookId,
    lesson_id: opts.lessonId,
  });
  useSessions.getState().setPending(s.id, `我想学教材里的「${opts.title}」这一课，先给我简单讲讲吧`);
  router.push(`/chat/${s.id}`);
}

/**
 * 节页：取本节的上课会话（POST /api/sessions {topic_id, pack_id, profile_id, textbook_id, lesson_id}，
 * 后端按 (user, pack, profile, topic) 幂等）并让 chat store 加载它。空会话由 chat store 自动让小灯开场。
 * 换学段（pack / profile 变了）会重新取。返回会话 id 与错误。
 * quiet = 场景课（游戏版）：空会话不让小灯自动开场、演示 / 练习后不自动点评与小结（见 store/chat.ts）。
 */
export function useLessonSession(
  topicId: string | null,
  enabled = true,
  from?: { textbookId?: string | null; lessonId?: string | null; quiet?: boolean },
) {
  const quiet = !!from?.quiet;
  const ready = useLearning((s) => s.ready);
  const packId = useLearning((s) => s.packId);
  const profileId = useLearning((s) => s.profileId);
  const currentTb = useLearning((s) => s.textbookId);
  const textbookId = from?.textbookId ?? currentTb;
  const lessonId = from?.lessonId ?? null;
  const [sessionId, setSessionId] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!topicId || !ready || !profileId || !enabled) return;
    let alive = true;
    setError(null);
    api
      .createSession({ topic_id: topicId, pack_id: packId, profile_id: profileId, textbook_id: textbookId, lesson_id: lessonId })
      .then((s) => {
        if (!alive) return;
        setSessionId(s.id);
        return useChat.getState().load(s.id, { quiet });
      })
      .catch((e: Error) => alive && setError(e.message));
    return () => {
      alive = false;
    };
    // 教材 / 课只做面包屑：换了不重建会话（后端也不按它分）
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [topicId, ready, packId, profileId, enabled, quiet]);

  return { sessionId, error };
}

/** 学习事件的相对时间：今天 / 昨天 / n 天前 / 月-日 */
export function relativeDay(iso: string, now = new Date()): string {
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return "";
  const day = (x: Date) => new Date(x.getFullYear(), x.getMonth(), x.getDate()).getTime();
  const diff = Math.round((day(now) - day(d)) / 86_400_000);
  if (diff <= 0) return "今天";
  if (diff === 1) return "昨天";
  if (diff < 7) return `${diff} 天前`;
  return `${d.getMonth() + 1}-${String(d.getDate()).padStart(2, "0")}`;
}

/** "昨天 21:40" / "10-23" 这类最近活动时间 */
export function recentTime(iso: string, now = new Date()): string {
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return "";
  const rel = relativeDay(iso, now);
  const hm = `${String(d.getHours()).padStart(2, "0")}:${String(d.getMinutes()).padStart(2, "0")}`;
  return rel === "今天" || rel === "昨天" ? `${rel} ${hm}` : rel;
}
