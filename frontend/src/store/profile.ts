// 课程包 + 唯一 profile（pack.default_profile）。数据结构版只有一个 profile（undergrad），不再让用户切换，
// 也不再存本机 / 回写账号；接口里仍按这个 profile_id 传参（表里的 profile_id 列不动）。

import { create } from "zustand";
import { api, type Pack } from "@/lib/api";

interface ProfileState {
  pack: Pack | null;
  /** 唯一 profile 的 id（= pack.default_profile）；pack 加载完之前为 null */
  profileId: string | null;
  loading: boolean;
  error: string | null;
  /** 幂等：已经加载过或正在加载就不重复请求 */
  load: () => Promise<Pack | null>;
}

export const useProfile = create<ProfileState>((set, get) => ({
  pack: null,
  profileId: null,
  loading: false,
  error: null,

  async load() {
    const { pack, loading } = get();
    if (pack || loading) return pack;
    set({ loading: true });
    try {
      const p = await api.pack();
      const id = p.profiles.some((x) => x.id === p.default_profile) ? p.default_profile : (p.profiles[0]?.id ?? p.default_profile);
      set({ pack: p, profileId: id, loading: false, error: null });
      return p;
    } catch (e) {
      set({ loading: false, error: (e as Error).message });
      return null;
    }
  },
}));
