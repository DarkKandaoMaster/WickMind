// 登录态：GET /api/auth/me 决定账号区显示用户名还是"本地使用 · 未登录"。
// 接口还没上线（404）或后端连不上时一律当作未登录，页面照常可用。
// 登录 / 注册 / 退出后：学段以账号为准、会话列表与首页三卡重新拉（登录后看到的是账号的数据）。

import { create } from "zustand";
import { api, type AuthUser } from "@/lib/api";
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
function afterSwitch(user: AuthUser | null) {
  if (user?.profile_id) useProfile.getState().adopt(user.profile_id);
  const pid = useProfile.getState().profileId;
  // 新注册的账号还没有学段偏好：把本机正在用的学段写上去，换台机器登录也是这个学段
  if (user && !user.profile_id && pid) void api.auth.patchMe({ profile_id: pid }).catch(() => undefined);
  // 身份变了：会话页缓存的会话属于上一个身份，清掉（否则直接回到那个地址会不经鉴权显示旧内容）
  useChat.getState().reset();
  void useSessions.getState().load();
  if (pid) void useOverview.getState().load(pid, true);
}

export const useAuth = create<AuthState>((set) => ({
  user: null,
  loaded: false,
  available: true,

  async refresh() {
    try {
      const { user } = await api.auth.me();
      set({ user, loaded: true, available: true });
      // 课程包已经先加载了（会话页直接打开）：这里补上采用账号学段；没加载完则由 useProfile.load() 读 user
      if (user?.profile_id) useProfile.getState().adopt(user.profile_id);
      return user;
    } catch (e) {
      set({ user: null, loaded: true, available: !(e as Error).message.startsWith("404") });
      return null;
    }
  },

  async login(username, password) {
    const { user } = await api.auth.login(username, password);
    set({ user, loaded: true, available: true });
    afterSwitch(user);
    return user;
  },

  async register(username, password) {
    const { user } = await api.auth.register(username, password);
    set({ user, loaded: true, available: true });
    afterSwitch(user);
    return user;
  },

  async logout() {
    try {
      await api.auth.logout();
    } finally {
      set({ user: null });
      afterSwitch(null);
    }
  },
}));
