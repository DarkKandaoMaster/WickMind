// 登录态：GET /api/auth/me 取当前账号。阶段三起强制登录：/me 401 = 未登录（404 兼容旧后端，也当未登录）。
// 页面上不会长时间停在"未登录"：没有 Cookie 时 middleware 直接跳 /login；Cookie 失效时任一接口 401 由 lib/api.ts 跳登录。
// 登录 / 注册成功后由表单整页跳回 next；退出登录后整页跳 /login（不留上一个身份的缓存）。

import { create } from "zustand";
import { api, setUnauthorizedHook, type AuthUser, type RegisterBody } from "@/lib/api";
import { useAssignments } from "@/store/assignments";
import { useChat } from "@/store/chat";

interface AuthState {
  user: AuthUser | null;
  /** 已经问过一次 /me（无论成败） */
  loaded: boolean;
  refresh: () => Promise<AuthUser | null>;
  login: (username: string, password: string) => Promise<AuthUser>;
  register: (username: string, password: string, display_name: string, invite_code: string) => Promise<AuthUser>;
  logout: () => Promise<void>;
}

/** 身份变了：清掉上一个身份的会话缓存与作业 */
function clearIdentityData() {
  useChat.getState().reset();
  useAssignments.getState().clear();
}

export const useAuth = create<AuthState>((set) => ({
  user: null,
  loaded: false,

  async refresh() {
    try {
      const { user } = await api.auth.me();
      set({ user, loaded: true });
      if (user) void useAssignments.getState().load(true);
      else useAssignments.getState().clear();
      return user;
    } catch {
      // 401（未登录）/ 404（旧后端）/ 连不上：都当未登录；受保护页面上的其它接口 401 会跳登录
      set({ user: null, loaded: true });
      useAssignments.getState().clear();
      return null;
    }
  },

  async login(username, password) {
    const { user } = await api.auth.login(username, password);
    clearIdentityData();
    set({ user, loaded: true });
    return user;
  },

  async register(username, password, display_name, invite_code) {
    const body: RegisterBody = { username, password, display_name, invite_code };
    const { user } = await api.auth.register(body);
    clearIdentityData();
    set({ user, loaded: true });
    return user;
  },

  async logout() {
    try {
      await api.auth.logout();
    } finally {
      clearIdentityData();
      set({ user: null });
    }
  },
}));

// 任一接口 401：清登录态（随后 lib/api.ts 整页跳 /login?next=…）
setUnauthorizedHook(() => {
  useAuth.setState({ user: null, loaded: true });
});
