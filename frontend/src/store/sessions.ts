// 侧边栏会话列表：游标分页 + 新建 / 重命名 / 删除（重命名与删除走乐观更新，失败回滚）。
// 后端只把"发过用户消息"的会话放进列表，所以刚建的空会话要等第一条消息发出后由 touch() 插进来。

import { create } from "zustand";
import { api, type SessionSummary } from "@/lib/api";

const PAGE = 30;

interface SessionsState {
  items: SessionSummary[];
  nextCursor: string | null;
  loading: boolean;
  /** 首页已经拉过一次（用来决定要不要显示"还没有对话"） */
  loaded: boolean;
  error: string | null;
  /**
   * 首页输入后携带到会话页的首条消息：`create()` → `setPending(id, text)` → 跳转，
   * 会话页 `load()` 时**核对 sessionId 相符**才消费并直接发出（此时不再触发主动开场）；
   * 不相符说明是上一次没消费掉的残留，直接丢弃。
   */
  pending: { sessionId: string; text: string; voice?: boolean } | null;

  load: () => Promise<void>;
  loadMore: () => Promise<void>;
  /** topicId 非空 = 上课会话（后端幂等：该知识点已有会话就直接返回它） */
  create: (profileId: string, topicId?: string | null) => Promise<SessionSummary>;
  rename: (id: string, title: string) => Promise<void>;
  remove: (id: string) => Promise<void>;
  /** 把一个会话摘要顶到列表最前（新会话首次插入 / 发完消息后重排） */
  touch: (s: SessionSummary) => void;
  /** 重新拉一次该会话的摘要（标题由后端按首条用户消息生成） */
  refresh: (id: string) => Promise<SessionSummary | null>;
  /** `setPending(id, text, {voice})` 记下（voice = 首页语音输入，回答完要自动朗读）；`setPending(null)` 清除 */
  setPending: (sessionId: string | null, text?: string, opts?: { voice?: boolean }) => void;
}

export const useSessions = create<SessionsState>((set, get) => ({
  items: [],
  nextCursor: null,
  loading: false,
  loaded: false,
  error: null,
  pending: null,

  async load() {
    if (get().loading) return;
    set({ loading: true, error: null });
    try {
      const page = await api.listSessions({ limit: PAGE });
      set({ items: page.items, nextCursor: page.next_cursor, loading: false, loaded: true });
    } catch (e) {
      set({ loading: false, loaded: true, error: (e as Error).message });
    }
  },

  async loadMore() {
    const { nextCursor, loading, items } = get();
    if (!nextCursor || loading) return;
    set({ loading: true });
    try {
      const page = await api.listSessions({ cursor: nextCursor, limit: PAGE });
      const seen = new Set(items.map((s) => s.id));
      set({
        items: [...items, ...page.items.filter((s) => !seen.has(s.id))],
        nextCursor: page.next_cursor,
        loading: false,
      });
    } catch (e) {
      set({ loading: false, error: (e as Error).message });
    }
  },

  async create(profileId, topicId) {
    // 新建的自由会话还没有用户消息，后端列表里查不到它；等 touch() 再插进列表
    return api.createSession({ profile_id: profileId, topic_id: topicId ?? null });
  },

  async rename(id, title) {
    const prev = get().items.find((s) => s.id === id) ?? null;
    set((st) => ({ items: st.items.map((s) => (s.id === id ? { ...s, title } : s)) }));
    try {
      const updated = await api.renameSession(id, title);
      set((st) => ({ items: st.items.map((s) => (s.id === id ? updated : s)) }));
    } catch (e) {
      // 只回滚这一条（整体回滚会丢掉这期间 loadMore() 追加的页）
      if (prev) set((st) => ({ items: st.items.map((s) => (s.id === id ? prev : s)) }));
      set({ error: (e as Error).message });
      throw e;
    }
  },

  async remove(id) {
    const prev = get().items.find((s) => s.id === id) ?? null;
    set((st) => ({ items: st.items.filter((s) => s.id !== id) }));
    try {
      await api.deleteSession(id);
    } catch (e) {
      // 只把这一条按 updated_at 顺序插回去，其余（含新翻的页）保持现状
      if (prev) set((st) => (st.items.some((s) => s.id === id) ? {} : { items: insertByUpdatedAt(st.items, prev) }));
      set({ error: (e as Error).message });
      throw e;
    }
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

/** 把一条摘要按 updated_at 倒序插回列表（删除失败回滚用） */
function insertByUpdatedAt(items: SessionSummary[], s: SessionSummary): SessionSummary[] {
  const t = new Date(s.updated_at).getTime();
  const at = items.findIndex((x) => new Date(x.updated_at).getTime() < t);
  if (at < 0) return [...items, s];
  return [...items.slice(0, at), s, ...items.slice(at)];
}

export type SessionGroupKey = "today" | "yesterday" | "week" | "older";

export const GROUP_LABEL: Record<SessionGroupKey, string> = {
  today: "今天",
  yesterday: "昨天",
  week: "7 天内",
  older: "更早",
};

const ORDER: SessionGroupKey[] = ["today", "yesterday", "week", "older"];

/** 按本地时间的"天"分组（不是按小时差），今天 / 昨天 / 7 天内 / 更早 */
export function groupSessions(items: SessionSummary[], now = new Date()): { key: SessionGroupKey; items: SessionSummary[] }[] {
  const startOfDay = (d: Date) => new Date(d.getFullYear(), d.getMonth(), d.getDate()).getTime();
  const today = startOfDay(now);
  const day = 86_400_000;
  const buckets: Record<SessionGroupKey, SessionSummary[]> = { today: [], yesterday: [], week: [], older: [] };
  for (const s of items) {
    const t = startOfDay(new Date(s.updated_at));
    const key: SessionGroupKey = t >= today ? "today" : t >= today - day ? "yesterday" : t >= today - 6 * day ? "week" : "older";
    buckets[key].push(s);
  }
  return ORDER.filter((k) => buckets[k].length > 0).map((k) => ({ key: k, items: buckets[k] }));
}
