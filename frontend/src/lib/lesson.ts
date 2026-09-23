// 进入某一节的上课会话：有会话 id 直接跳；没有就 POST /api/sessions {profile_id, topic_id}（后端幂等，
// 已有上课会话会直接返回它）。首页三卡、地图、顶栏"下一节"、掌握度卡、"去上这一节"卡共用。

import type { useRouter } from "next/navigation";
import { useSessions } from "@/store/sessions";

type Router = ReturnType<typeof useRouter>;

export async function openLesson(
  router: Router,
  opts: { profileId: string; topicId: string; sessionId?: string | null },
): Promise<boolean> {
  try {
    const id = opts.sessionId || (await useSessions.getState().create(opts.profileId, opts.topicId)).id;
    router.push(`/chat/${id}`);
    return true;
  } catch {
    return false; // 建会话失败：留在原页面
  }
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
