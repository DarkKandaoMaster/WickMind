// 当前学习上下文：学段 stageId → 课程包 packId + profileId（按 catalog 推）+ 教材 textbookId。
// - 登录后以账号为准（user.stage_id / pack_id / profile_id / textbook_id）；账号没选过学段时用本机记的，再没有用 catalog.default。
// - 账号 / 本机记的学段不在 catalog 里（例如 2026-11-29 起隐藏的大学学段，老账号还留着）：按"没选过学段"处理——
//   先用默认学段画页面（不写回账号），外壳弹全屏选择面板，选了之后才 PATCH /me。
// - 未登录（或账号没选过）存本机 localStorage `wickmind.learning`。
// - setStage / setTextbook：本机立刻切换 + 已登录时 PATCH /api/auth/me {stage_id, textbook_id}（不发 profile_id）。
// - 每次切换都调 lib/api.ts 的 setApiContext()，没显式传参的 api.* 自动带上 pack_id / profile_id / textbook_id；
//   store/course.ts 订阅这里的 key（pack/profile/textbook），变了就作废缓存并重拉。
// - adopt(user) 由外壳在登录态确定后调用（components/shell/app-shell.tsx）；load() 等上下文确定后返回当前课程包。
// 这里不静态引用 store/auth（auth → chat → learning 会成环），PATCH 后用动态 import 回写账号。

import { create } from "zustand";
import { api, setApiContext, type AuthUser, type Catalog, type Pack, type Profile } from "@/lib/api";
import { stageOf, useCatalog } from "@/store/catalog";

const STORAGE_KEY = "wickmind.learning";

export interface LearningSelection {
  stageId: string | null;
  packId: string | null;
  profileId: string | null;
  textbookId: string | null;
}

interface LearningState extends LearningSelection {
  /** 上下文已确定（pack / profile 已知），课程目录等可以按它拉了 */
  ready: boolean;
  /** 用户选过学段（账号有 stage_id 或本机存过）；false 时外壳弹全屏选择面板 */
  chosen: boolean;
  /** adopt 时是否已登录（决定切换时要不要 PATCH /me） */
  loggedIn: boolean;
  /** 当前课程包与 profile（pack 加载完之前为 null） */
  pack: Pack | null;
  profile: Profile | null;
  error: string | null;

  /** 登录态确定后调用：按账号 / 本机 / 默认确定上下文（幂等，相同就不动） */
  adopt: (user: AuthUser | null) => Promise<void>;
  /** 等上下文确定后返回当前课程包（兼容旧 useProfile.load） */
  load: () => Promise<Pack | null>;
  /** 取某个课程包（按 id 缓存；缺省 = 当前） */
  getPack: (packId?: string | null) => Promise<Pack | null>;
  /** 换学段（教材缺省 = 当前教材若属于该学段，否则该学段第一本） */
  setStage: (stageId: string, textbookId?: string | null) => Promise<void>;
  /** 换教材（教材属于别的学段时连学段一起换） */
  setTextbook: (textbookId: string) => Promise<void>;
}

/** 缓存键：课程目录 / 学习记录按它作废 */
export const learningKey = (s: Pick<LearningSelection, "packId" | "profileId" | "textbookId">) =>
  `${s.packId ?? ""}/${s.profileId ?? ""}/${s.textbookId ?? ""}`;

function readLocal(): { stageId: string | null; textbookId: string | null } | null {
  try {
    const raw = window.localStorage.getItem(STORAGE_KEY);
    if (!raw) return null;
    const v = JSON.parse(raw) as { stageId?: unknown; textbookId?: unknown };
    if (typeof v.stageId !== "string" || !v.stageId) return null;
    return { stageId: v.stageId, textbookId: typeof v.textbookId === "string" && v.textbookId ? v.textbookId : null };
  } catch {
    return null;
  }
}

function writeLocal(stageId: string | null, textbookId: string | null) {
  try {
    if (stageId) window.localStorage.setItem(STORAGE_KEY, JSON.stringify({ stageId, textbookId }));
  } catch {
    /* 隐私模式等：只是不记住 */
  }
}

/** 学段 + 想要的教材 → 完整上下文（教材必须属于该学段，否则取该学段第一本；catalog 兜底时教材为空） */
function resolve(catalog: Catalog, stageId: string | null, textbookId: string | null, fallbackTb?: string | null): LearningSelection | null {
  const st = stageOf(stageId, catalog) ?? stageOf(catalog.default.stage, catalog) ?? catalog.stages[0] ?? null;
  if (!st) return null;
  const owns = (id: string | null | undefined) => !!id && st.textbooks.some((t) => t.id === id);
  const tb = owns(textbookId)
    ? textbookId
    : owns(fallbackTb)
      ? fallbackTb!
      : st.id === catalog.default.stage && owns(catalog.default.textbook)
        ? catalog.default.textbook
        : (st.textbooks[0]?.id ?? textbookId ?? null);
  return { stageId: st.id, packId: st.pack, profileId: st.profile, textbookId: tb };
}

const packCache = new Map<string, Pack>();
const packLoading = new Map<string, Promise<Pack | null>>();
let waiters: (() => void)[] = [];

export const useLearning = create<LearningState>((set, get) => {
  /** 写入上下文：同步 api 上下文，按需拉课程包 */
  const apply = (sel: LearningSelection, extra: Partial<LearningState>) => {
    const prev = get();
    const same = prev.ready && learningKey(prev) === learningKey(sel) && prev.stageId === sel.stageId;
    setApiContext({ packId: sel.packId, profileId: sel.profileId, textbookId: sel.textbookId });
    const cached = sel.packId ? (packCache.get(sel.packId) ?? null) : null;
    set({
      ...sel,
      ...extra,
      ready: true,
      ...(same ? {} : { pack: cached, profile: cached?.profiles.find((p) => p.id === sel.profileId) ?? null }),
    });
    const w = waiters;
    waiters = [];
    w.forEach((f) => f());
    if (!cached && sel.packId) {
      void get()
        .getPack(sel.packId)
        .then((p) => {
          if (p && get().packId === p.id) set({ pack: p, profile: p.profiles.find((x) => x.id === get().profileId) ?? null });
        });
    }
  };

  /** 已登录时把选择写回账号；回包里的账号交给 auth store */
  const persist = async (stageId: string, textbookId: string | null) => {
    writeLocal(stageId, textbookId);
    if (!get().loggedIn) return;
    try {
      const { user } = await api.auth.updateMe({ stage_id: stageId, ...(textbookId ? { textbook_id: textbookId } : {}) });
      const { useAuth } = await import("@/store/auth");
      if (user && "id" in user) useAuth.setState({ user });
    } catch (e) {
      set({ error: `学段没能保存到账号：${(e as Error).message}` });
    }
  };

  return {
    stageId: null,
    packId: null,
    profileId: null,
    textbookId: null,
    ready: false,
    chosen: false,
    loggedIn: false,
    pack: null,
    profile: null,
    error: null,

    async adopt(user) {
      const catalog = await useCatalog.getState().load();
      // 本机记的学段已不在目录里（隐藏 / 删掉了）就当没记过
      const rawLocal = readLocal();
      const local = rawLocal && stageOf(rawLocal.stageId, catalog) ? rawLocal : null;
      if (user?.stage_id && stageOf(user.stage_id, catalog)) {
        const sel = resolve(catalog, user.stage_id, user.textbook_id ?? null);
        if (!sel) return;
        // 账号里的 pack / profile 优先（后端按 catalog 推的），catalog 兜底时也能用
        apply({ ...sel, packId: user.pack_id || sel.packId, profileId: user.profile_id || sel.profileId }, { chosen: true, loggedIn: true });
        writeLocal(sel.stageId, sel.textbookId);
        return;
      }
      // 账号的学段不在目录里（隐藏的大学学段等）：落到下面，按没选过学段处理（不用账号的 pack / profile，免得和学段对不上）
      // 老账号：没有 stage_id 但有 profile_id → 按 profile 认学段（认不出就同样当没选过）
      const byProfile = !user?.stage_id && user?.profile_id
        ? catalog.stages.find((s) => s.profile === user.profile_id && (!user.pack_id || s.pack === user.pack_id))
        : null;
      // 账号带着目录里没有的学段时连本机记的也不用（本机记的可能是别的账号的），只弹面板让本人选
      const stageId = byProfile?.id ?? (user?.stage_id ? null : local?.stageId) ?? null;
      const sel = resolve(catalog, stageId, user?.textbook_id ?? local?.textbookId ?? null);
      if (!sel) return;
      const chosen = !!stageId;
      apply(sel, { chosen, loggedIn: !!user });
      // 未登录时选过的学段：登录后补写到账号
      if (user && chosen && sel.stageId) void persist(sel.stageId, sel.textbookId);
    },

    async load() {
      if (!get().ready) await new Promise<void>((resolveWait) => waiters.push(resolveWait));
      return get().pack ?? get().getPack(get().packId);
    },

    async getPack(packId) {
      const id = packId ?? get().packId;
      if (!id) return null;
      const hit = packCache.get(id);
      if (hit) return hit;
      const running = packLoading.get(id);
      if (running) return running;
      const job = api
        .pack(id)
        .then((p) => {
          packCache.set(id, p);
          if (p.id !== id) packCache.set(p.id, p);
          return p;
        })
        .catch((e: Error) => {
          set({ error: e.message });
          return null;
        })
        .finally(() => packLoading.delete(id));
      packLoading.set(id, job);
      return job;
    },

    async setStage(stageId, textbookId) {
      const catalog = await useCatalog.getState().load();
      const sel = resolve(catalog, stageId, textbookId ?? null, get().textbookId);
      if (!sel || !sel.stageId) return;
      set({ error: null });
      apply(sel, { chosen: true });
      await persist(sel.stageId, sel.textbookId);
    },

    async setTextbook(textbookId) {
      const catalog = await useCatalog.getState().load();
      const owner = catalog.stages.find((s) => s.textbooks.some((t) => t.id === textbookId));
      await get().setStage(owner?.id ?? get().stageId ?? catalog.default.stage, textbookId);
    },
  };
});
