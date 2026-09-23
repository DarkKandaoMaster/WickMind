// 外壳状态：侧边栏折叠。放在 store 里而不是 app-shell.tsx——
// sidebar.tsx / 会话页都要读它，留在组件里会和 AppShell 形成循环 import。

import { create } from "zustand";

const KEY = "wickmind.sidebar";

/** 首页大输入框的 id：Ctrl K / 新对话 回到首页后聚焦它 */
export const HOME_INPUT_ID = "home-ask";

interface ShellState {
  collapsed: boolean;
  /** 从 localStorage 读回折叠状态（首帧一律展开，避免 hydration 不一致） */
  hydrate: () => void;
  toggle: () => void;
}

export const useShell = create<ShellState>((set, get) => ({
  collapsed: false,
  hydrate() {
    try {
      if (window.localStorage.getItem(KEY) === "1") set({ collapsed: true });
    } catch {
      /* 隐私模式，忽略 */
    }
  },
  toggle() {
    const collapsed = !get().collapsed;
    try {
      window.localStorage.setItem(KEY, collapsed ? "1" : "0");
    } catch {
      /* 忽略 */
    }
    set({ collapsed });
  },
}));
