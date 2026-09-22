// 课程包 + 当前学段。学段是**用户属性**（全局设置，存 localStorage），不是会话属性；
// 会话仍各自带 profile_id，历史回放按会话自己的学段渲染。
// 课程包只有一个 profile 时（将来的数据结构版）侧边栏不渲染学段选择器。

import { create } from "zustand";
import { api, type Pack, type Profile } from "@/lib/api";

const KEY = "wickmind.profile";

function stored(): string | null {
  if (typeof window === "undefined") return null;
  try {
    return window.localStorage.getItem(KEY);
  } catch {
    return null;
  }
}

function persist(id: string) {
  try {
    window.localStorage.setItem(KEY, id);
  } catch {
    /* 隐私模式下写不进去，忽略 */
  }
}

interface ProfileState {
  pack: Pack | null;
  /** 当前学段 id；pack 加载完之前为 null */
  profileId: string | null;
  loading: boolean;
  error: string | null;
  /** 幂等：已经加载过或正在加载就不重复请求 */
  load: () => Promise<Pack | null>;
  setProfile: (id: string) => void;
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
      // 存的 id 不在 pack.profiles 里（换了课程包）→ 回退到默认学段
      const saved = stored();
      const id = p.profiles.some((x) => x.id === saved) ? saved! : p.default_profile;
      set({ pack: p, profileId: id, loading: false, error: null });
      return p;
    } catch (e) {
      set({ loading: false, error: (e as Error).message });
      return null;
    }
  },

  setProfile(id) {
    if (!get().pack?.profiles.some((p) => p.id === id)) return;
    persist(id);
    set({ profileId: id });
  },
}));

/** 当前学段对象（pack 未加载时为 null） */
export function useCurrentProfile(): Profile | null {
  return useProfile((s) => s.pack?.profiles.find((p) => p.id === s.profileId) ?? null);
}

export function profileOf(pack: Pack | null, id: string | null | undefined): Profile | null {
  if (!pack || !id) return null;
  return pack.profiles.find((p) => p.id === id) ?? null;
}
