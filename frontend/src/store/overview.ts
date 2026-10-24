// 首页"按路线上课"三卡 + 侧边栏"学习地图 已掌握 / 总节数"共用的一份 /api/learner/overview。
// 接口 404（后端上课模式还没上线）时 data 为 null：三卡整段不渲染、侧边栏不显示计数。

import { create } from "zustand";
import { api, type Overview } from "@/lib/api";

interface OverviewState {
  data: Overview | null;
  /** data 属于哪个 profile（课程包只有一个） */
  profileId: string | null;
  loading: boolean;
  /** force = 学习记录变了（练习完成 / 重置 / 登录切换），不管缓存重新拉 */
  load: (profileId: string, force?: boolean) => Promise<void>;
}

let seq = 0;

export const useOverview = create<OverviewState>((set, get) => ({
  data: null,
  profileId: null,
  loading: false,

  async load(profileId, force) {
    if (!force && get().profileId === profileId && (get().data || get().loading)) return;
    const my = ++seq;
    set((s) => ({ loading: true, profileId, data: s.profileId === profileId ? s.data : null }));
    try {
      const data = await api.getOverview(profileId);
      if (my === seq) set({ data, loading: false });
    } catch {
      if (my === seq) set({ data: null, loading: false });
    }
  },
}));
