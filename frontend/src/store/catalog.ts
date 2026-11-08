// 学段与教材总表：GET /api/catalog（免登录）拉一次缓存。选择面板、顶栏胶囊、注册页、演示账号按钮共用。
// 接口拿不到（后端还没上 / 连不上）时退回 lib/stages.ts 的五档学段常量（没有教材），页面照样能选学段。
// 选择面板的开关也放在这里：顶栏渲染面板，目录页的"切换"按钮只调 openPanel()。

import { create } from "zustand";
import { api, type Catalog, type CatalogStage, type CatalogTextbook } from "@/lib/api";
import { FALLBACK_CATALOG } from "@/lib/stages";

/** 面板形态：popover = 顶栏弹层；first = 第一次进入的全屏选择 */
export type PanelMode = "popover" | "first";

interface CatalogState {
  catalog: Catalog | null;
  /** true = 接口失败，catalog 是本地兜底（只有学段，没有教材） */
  fallback: boolean;
  loading: boolean;
  error: string | null;
  /** 幂等：已加载 / 加载中就复用 */
  load: (force?: boolean) => Promise<Catalog>;
  panel: PanelMode | null;
  openPanel: (mode?: PanelMode) => void;
  closePanel: () => void;
}

let pending: Promise<Catalog> | null = null;

export const useCatalog = create<CatalogState>((set, get) => ({
  catalog: null,
  fallback: false,
  loading: false,
  error: null,
  panel: null,

  async load(force) {
    const have = get().catalog;
    if (have && !force && !get().fallback) return have;
    if (pending && !force) return pending;
    set({ loading: true });
    pending = (async () => {
      try {
        const c = await api.catalog();
        set({ catalog: c, fallback: false, loading: false, error: null });
        return c;
      } catch (e) {
        const c = get().catalog && !get().fallback ? get().catalog! : FALLBACK_CATALOG;
        set({ catalog: c, fallback: c === FALLBACK_CATALOG, loading: false, error: (e as Error).message });
        return c;
      } finally {
        pending = null;
      }
    })();
    return pending;
  },

  openPanel(mode = "popover") {
    set({ panel: mode });
  },
  closePanel() {
    set({ panel: null });
  },
}));

/** 按 id 找学段（catalog 没加载时为 null） */
export function stageOf(id: string | null | undefined, catalog: Catalog | null = useCatalog.getState().catalog): CatalogStage | null {
  if (!id || !catalog) return null;
  return catalog.stages.find((s) => s.id === id) ?? null;
}

/** 按 id 找教材（在所有学段里找；找到时连同所在学段一起返回） */
export function textbookOf(
  id: string | null | undefined,
  catalog: Catalog | null = useCatalog.getState().catalog,
): (CatalogTextbook & { stage: CatalogStage }) | null {
  if (!id || !catalog) return null;
  for (const st of catalog.stages) {
    const tb = st.textbooks.find((t) => t.id === id);
    if (tb) return { ...tb, stage: st };
  }
  return null;
}

/** 某学段可选的教材（catalog 里的顺序就是展示顺序） */
export function textbooksFor(stageId: string | null | undefined, catalog: Catalog | null = useCatalog.getState().catalog): CatalogTextbook[] {
  return stageOf(stageId, catalog)?.textbooks ?? [];
}

/** 按版本短名分组（浙教版 / 人教版 …；义务教育只有"教学指南"一组），组内保持 catalog 顺序 */
export function seriesGroups(textbooks: CatalogTextbook[]): { short: string; publisher: string; series: string; items: CatalogTextbook[] }[] {
  const out: { short: string; publisher: string; series: string; items: CatalogTextbook[] }[] = [];
  for (const tb of textbooks) {
    const g = out.find((x) => x.short === tb.short);
    if (g) g.items.push(tb);
    else out.push({ short: tb.short, publisher: tb.publisher, series: tb.series, items: [tb] });
  }
  return out;
}

/** 册名缩写给胶囊用："选择性必修 4" → "选必 4"（只是显示上的通用缩写） */
export function shortVolume(volume: string): string {
  return volume.replace("选择性必修", "选必").replace(/\s+/g, " ").trim();
}
