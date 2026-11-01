// 会话创建 / 首条消息携带 / 摘要同步（侧边栏会话列表已删，列表、重命名、删除不再在前端使用）。
// 后端只把"发过用户消息"的会话放进列表，所以刚建的空会话要等第一条消息发出后由 touch() 插进来。

import { create } from "zustand";
import { api, type SessionSummary } from "@/lib/api";

interface SessionsState {
  items: SessionSummary[];
  /**
   * 首页输入后携带到会话页的首条消息：`create()` → `setPending(id, text)` → 跳转，
   * 会话页 `load()` 时**核对 sessionId 相符**才消费并直接发出（此时不再触发主动开场）；
   * 不相符说明是上一次没消费掉的残留，直接丢弃。
   */
  pending: { sessionId: string; text: string; voice?: boolean } | null;

  /** topicId 非空 = 上课会话（后端幂等：该知识点已有会话就直接返回它） */
  create: (profileId: string, topicId?: string | null) => Promise<SessionSummary>;
  /** 把一个会话摘要顶到列表最前（新会话首次插入 / 发完消息后重排） */
  touch: (s: SessionSummary) => void;
  /** 重新拉一次该会话的摘要（标题由后端按首条用户消息生成） */
  refresh: (id: string) => Promise<SessionSummary | null>;
  /** `setPending(id, text, {voice})` 记下（voice = 首页语音输入，回答完要自动朗读）；`setPending(null)` 清除 */
  setPending: (sessionId: string | null, text?: string, opts?: { voice?: boolean }) => void;
}

export const useSessions = create<SessionsState>((set, get) => ({
  items: [],
  pending: null,

  async create(profileId, topicId) {
    // 新建的自由会话还没有用户消息，后端列表里查不到它；等 touch() 再插进列表
    return api.createSession({ profile_id: profileId, topic_id: topicId ?? null });
  },

  touch(s) {
    set((st) => ({ items: [s, ...st.items.filter((x) => x.id !== s.id)] }));
  },

  async refresh(id) {
    try {
      const summary = toSummary(await api.getSession(id));
      get().touch(summary);
      return summary;
    } catch {
      return null; // 列表不同步不影响对话本身
    }
  },

  setPending(sessionId, text, opts) {
    set({ pending: sessionId === null ? null : { sessionId, text: text ?? "", voice: opts?.voice } });
  },
}));

/** 会话详情 → 列表摘要（去掉 messages / lesson） */
export function toSummary(d: SessionSummary): SessionSummary {
  return {
    id: d.id,
    pack_id: d.pack_id,
    profile_id: d.profile_id,
    title: d.title,
    created_at: d.created_at,
    updated_at: d.updated_at,
    topic_id: d.topic_id ?? null,
    topic: d.topic ?? null,
  };
}
