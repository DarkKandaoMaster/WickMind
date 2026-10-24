// 登录态：GET /api/auth/me 决定账号区显示用户名还是"本地使用 · 未登录"。
// 接口还没上线（404）或后端连不上时一律当作未登录，页面照常可用。
// 登录 / 注册 / 退出后：会话列表、首页三卡与待做作业重新拉（登录后看到的是账号的数据）。

import { create } from "zustand";
import { api, type AuthUser } from "@/lib/api";
import { useAssignments } from "@/store/assignments";
import { useChat } from "@/store/chat";
import { useOverview } from "@/store/overview";
import { useProfile } from "@/store/profile";
import { useSessions } from "@/store/sessions";

interface AuthState {
  user: AuthUser | null;
  /** 已经问过一次 /me（无论成败） */
  loaded: boolean;
  /** 后端有没有登录接口（/me 404 = 旧后端，登录入口照常显示但会提示） */
  available: boolean;
  refresh: () => Promise<AuthUser | null>;
  login: (username: string, password: string) => Promise<AuthUser>;
  register: (username: string, password: string) => Promise<AuthUser>;
  logout: () => Promise<void>;
}

/** 账号切换后刷新依赖身份的数据 */
function afterSwitch() {
  const pid = useProfile.getState().profileId;
  // 身份变了：会话页缓存的会话属于上一个身份，清掉（否则直接回到那个地址会不经鉴权显示旧内容）
  useChat.getState().reset();
  void useSessions.getState().load();
  if (pid) void useOverview.getState().load(pid, true);
  // 作业只属于登录的学生：先清空，登录了再拉
  useAssignments.getState().clear();
  if (useAuth.getState().user) void useAssignments.getState().load(true);
}

export const useAuth = create<AuthState>((set) => ({
  user: null,
  loaded: false,
  available: true,

  async refresh() {
    try {
      const { user } = await api.auth.me();
      set({ user, loaded: true, available: true });
      if (user) void useAssignments.getState().load(true);
      else useAssignments.getState().clear();
      return user;
    } catch (e) {
      set({ user: null, loaded: true, available: !(e as Error).message.startsWith("404") });
      return null;
    }
  },

  async login(username, password) {
    const { user } = await api.auth.login(username, password);
    set({ user, loaded: true, available: true });
    afterSwitch();
    return user;
  },

  async register(username, password) {
    const { user } = await api.auth.register(username, password);
    set({ user, loaded: true, available: true });
    afterSwitch();
    return user;
  },

  async logout() {
    try {
      await api.auth.logout();
    } finally {
      set({ user: null });
      afterSwitch();
    }
  },
}));
