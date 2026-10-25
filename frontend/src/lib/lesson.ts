// 进入某一节：课堂版起统一去节页 /course/<topicId>（节页自己建 / 取本节的上课会话，挂在右侧"问小灯"里）。
// 首页、课程、进度、作业卡、旧的 /chat 页共用。

import { useEffect, useState } from "react";
import type { useRouter } from "next/navigation";
import { useChat } from "@/store/chat";
import { useProfile } from "@/store/profile";
import { useSessions } from "@/store/sessions";

type Router = ReturnType<typeof useRouter>;

export async function openLesson(router: Router, opts: { profileId?: string | null; topicId: string; sessionId?: string | null }): Promise<boolean> {
  router.push(`/course/${encodeURIComponent(opts.topicId)}`);
  return true;
}

/**
 * 节页 / 做作业页：取本节的上课会话（POST /api/sessions {topic_id}，后端幂等）并让 chat store 加载它。
 * 空会话由 chat store 自动让小灯开场（预习讲解）。返回会话 id 与错误。
 */
export function useLessonSession(topicId: string | null, enabled = true) {
  const profileId = useProfile((s) => s.profileId);
  const loadPack = useProfile((s) => s.load);
  const [sessionId, setSessionId] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!profileId) void loadPack();
  }, [profileId, loadPack]);

  useEffect(() => {
    if (!topicId || !profileId || !enabled) return;
    let alive = true;
    setError(null);
    useSessions
      .getState()
      .create(profileId, topicId)
      .then((s) => {
        if (!alive) return;
        setSessionId(s.id);
        return useChat.getState().load(s.id);
      })
      .catch((e: Error) => alive && setError(e.message));
    return () => {
      alive = false;
    };
  }, [topicId, profileId, enabled]);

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
