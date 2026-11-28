"use client";

// 游戏页上的"学段 · 教材"选择面板（游戏页不套导航外壳，顶栏里的 StageChip 不在，面板由这里挂）：
// 首页的"换学段 / 教材"按钮、账号菜单都调 useCatalog.openPanel()；第一次进入（没选过学段）全屏弹出。
// 面板本身沿用 components/catalog/catalog-panel.tsx（方格纸组件），外面包一层游戏风遮罩。

import { useEffect, useRef } from "react";
import { CatalogPanel } from "@/components/catalog/catalog-panel";
import type { SceneStyle } from "@/lib/game";
import { useCatalog } from "@/store/catalog";
import { useLearning } from "@/store/learning";

export function GameCatalogHost({ gameStyle }: { gameStyle: SceneStyle }) {
  const panel = useCatalog((s) => s.panel);
  const openPanel = useCatalog((s) => s.openPanel);
  const closePanel = useCatalog((s) => s.closePanel);
  const ready = useLearning((s) => s.ready);
  const chosen = useLearning((s) => s.chosen);
  const asked = useRef(false);

  useEffect(() => {
    if (ready && !chosen && !asked.current) {
      asked.current = true;
      openPanel("first");
    }
  }, [ready, chosen, openPanel]);

  useEffect(() => {
    if (!panel) return;
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && panel === "popover" && closePanel();
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [panel, closePanel]);

  if (!panel) return null;
  return (
    <div
      className="fixed inset-0 z-[70] flex items-center justify-center overflow-y-auto p-4 text-ink"
      style={{ background: gameStyle === "teen" ? "rgba(8,14,22,.6)" : "rgba(20,24,40,.45)", backdropFilter: "blur(3px)" }}
      onClick={(e) => panel === "popover" && e.target === e.currentTarget && closePanel()}
    >
      <div
        role="dialog"
        aria-modal="true"
        aria-label="切换学段与教材"
        className="flex max-h-[calc(100dvh-32px)] w-[min(900px,100%)] flex-col overflow-hidden rounded-[24px] bg-bg p-3 shadow-[0_20px_60px_rgba(0,0,0,.35)] md:p-5"
      >
        <CatalogPanel mode={panel} onClose={closePanel} />
      </div>
    </div>
  );
}
