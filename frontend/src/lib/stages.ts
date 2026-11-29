// 学段兜底：正常情况下学段与教材一律来自 GET /api/catalog（store/catalog.ts）。
// 只有接口拿不到（后端还没上 / 连不上）时，注册页、演示账号按钮、选择面板退回这里的学段（施工说明 §1），没有教材。
// 大学学段 2026-11-29 起隐藏（packs/catalog.yaml 里 hidden: true，接口不返回），这里也注释掉；恢复时一起放开。

import type { Catalog, CatalogStage } from "@/lib/api";

const STAGES: CatalogStage[] = [
  { id: "primary-low", name: "小学低年级", grades: "1～3 年级", pack: "k12-ai", profile: "p1", textbooks: [] },
  { id: "primary-high", name: "小学高年级", grades: "4～6 年级", pack: "k12-ai", profile: "p2", textbooks: [] },
  { id: "junior", name: "初中", grades: "7～9 年级", pack: "k12-ai", profile: "p3", textbooks: [] },
  { id: "senior", name: "高中", grades: "10～12 年级", pack: "k12-ai", profile: "p4", textbooks: [] },
  // { id: "university", name: "大学", grades: "本科", pack: "data-structures", profile: "undergrad", textbooks: [] },
];

/** catalog 接口失败时的兜底总表（default.textbook 为空串 = 不指定教材，由后端取学段默认） */
export const FALLBACK_CATALOG: Catalog = { stages: STAGES, default: { stage: "primary-high", textbook: "" } };
