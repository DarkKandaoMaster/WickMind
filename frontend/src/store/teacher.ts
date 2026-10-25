// 老师端共用：我的班级列表 + 当前班级（顶栏课程名、课程目录、作业、班级页共用一份）。
// 当前班级记在 localStorage（wickmind.teacher.class）；页面也可以用 ?class=<id> 指定（pick 会顺手记下）。

import { create } from "zustand";
import { api, type ClassInfo } from "@/lib/api";

const CLASS_KEY = "wickmind.teacher.class";

interface TeacherState {
  classes: ClassInfo[] | null;
  classId: string | null;
  /** 拉班级列表失败（403 非老师 / 401）时的错误，页面据此显示空态 */
  error: unknown;
  load: (force?: boolean) => Promise<ClassInfo[] | null>;
  pick: (id: string) => void;
}

let loading: Promise<ClassInfo[] | null> | null = null;

function savedClass(): string | null {
  try {
    return localStorage.getItem(CLASS_KEY);
  } catch {
    return null;
  }
}

export const useTeacher = create<TeacherState>((set, get) => ({
  classes: null,
  classId: null,
  error: null,

  async load(force) {
    if (!force && get().classes) return get().classes;
    if (!force && loading) return loading;
    loading = (async () => {
      try {
        const classes = await api.teacher.classes.list();
        const cur = get().classId;
        const want = [cur, savedClass()].find((id) => id && classes.some((c) => c.id === id));
        set({ classes, classId: want ?? classes[0]?.id ?? null, error: null });
        return classes;
      } catch (e) {
        set({ error: e });
        return null;
      } finally {
        loading = null;
      }
    })();
    return loading;
  },

  pick(id) {
    set({ classId: id });
    try {
      localStorage.setItem(CLASS_KEY, id);
    } catch {
      /* 无痕模式 */
    }
  },
}));

/** 当前班级对象 */
export function useCurrentClass(): ClassInfo | null {
  return useTeacher((s) => s.classes?.find((c) => c.id === s.classId) ?? null);
}
