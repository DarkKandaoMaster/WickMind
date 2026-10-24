// 学生端作业：首页"待做作业"卡片（GET /api/assignments）与上课顶栏的作业胶囊（GET /api/assignments/for-topic/{topic}）。
// 未登录（401）/ 后端没有作业接口（404）时 list 为 null，页面整段不渲染。登录态变化后由 store/auth.ts 调 load(true)。

import { create } from "zustand";
import { api, type StudentAssignment } from "@/lib/api";

interface AssignmentsState {
  /** 本班已开放、未归档的作业（未完成在前）；null = 未登录 / 接口不可用 / 还没拉 */
  list: StudentAssignment[] | null;
  loading: boolean;
  /** 某一节相关的未完成作业（topic_id → 列表），顶栏胶囊用 */
  byTopic: Record<string, StudentAssignment[]>;
  load: (force?: boolean) => Promise<void>;
  loadTopic: (topicId: string) => Promise<void>;
  /** 退出登录 / 换账号：清空 */
  clear: () => void;
}

let seq = 0;
const topicSeq: Record<string, number> = {};

export const useAssignments = create<AssignmentsState>((set, get) => ({
  list: null,
  loading: false,
  byTopic: {},

  async load(force) {
    if (!force && (get().list || get().loading)) return;
    const my = ++seq;
    set({ loading: true });
    try {
      const list = await api.assignments.list();
      if (my === seq) set({ list, loading: false });
    } catch {
      if (my === seq) set({ list: null, loading: false });
    }
  },

  async loadTopic(topicId) {
    const my = (topicSeq[topicId] = (topicSeq[topicId] ?? 0) + 1);
    try {
      const items = await api.assignments.forTopic(topicId);
      if (my === topicSeq[topicId]) set((s) => ({ byTopic: { ...s.byTopic, [topicId]: items } }));
    } catch {
      if (my === topicSeq[topicId]) set((s) => ({ byTopic: { ...s.byTopic, [topicId]: [] } }));
    }
  },

  clear() {
    seq++;
    set({ list: null, loading: false, byTopic: {} });
  },
}));

/** 截止时间的相对说法：不设截止 / 已逾期 / 今天截止 / 明天截止 / 还剩 n 天 */
export function dueText(dueIso: string | null, now = new Date()): string {
  if (!dueIso) return "不设截止";
  const due = new Date(dueIso);
  if (Number.isNaN(due.getTime())) return "";
  if (due.getTime() < now.getTime()) return "已逾期";
  const day = (x: Date) => new Date(x.getFullYear(), x.getMonth(), x.getDate()).getTime();
  const diff = Math.round((day(due) - day(now)) / 86_400_000);
  if (diff <= 0) return "今天截止";
  if (diff === 1) return "明天截止";
  return `还剩 ${diff} 天`;
}

/** 本地时间 "10-29 08:00"（跨年带年份） */
export function shortDateTime(iso: string | null, now = new Date()): string {
  if (!iso) return "";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return "";
  const p = (n: number) => String(n).padStart(2, "0");
  const md = `${p(d.getMonth() + 1)}-${p(d.getDate())} ${p(d.getHours())}:${p(d.getMinutes())}`;
  return d.getFullYear() === now.getFullYear() ? md : `${d.getFullYear()}-${md}`;
}

export const KIND_LABEL = { preview: "预习", homework: "作业" } as const;

export const STATUS_LABEL = {
  done: "已完成",
  late: "迟交",
  overdue: "已逾期",
  in_progress: "进行中",
  not_started: "未开始",
} as const;
