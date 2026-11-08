"use client";

// 顶栏左侧的"学段 · 教材"胶囊（如"高中 · 浙教版 选必 4 ▾"；手机上只显示学段名），点开是选择面板弹层。
// 第一次进入（账号没有 stage_id、本机也没选过）全屏弹出选择面板；之后只在这里（或目录页"切换"、账号菜单）打开弹层。
// 面板的开关状态在 store/catalog.ts（openPanel / closePanel），别的页面只调 openPanel()。

import { useEffect, useRef } from "react";
import { createPortal } from "react-dom";
import { CatalogPanel } from "./catalog-panel";
import { shortVolume, stageOf, textbookOf, useCatalog } from "@/store/catalog";
import { useLearning } from "@/store/learning";
import { cn } from "@/lib/utils";

export function StageChip() {
  const catalog = useCatalog((s) => s.catalog);
  const panel = useCatalog((s) => s.panel);
  const openPanel = useCatalog((s) => s.openPanel);
  const closePanel = useCatalog((s) => s.closePanel);
  const ready = useLearning((s) => s.ready);
  const chosen = useLearning((s) => s.chosen);
  const stageId = useLearning((s) => s.stageId);
  const textbookId = useLearning((s) => s.textbookId);
  const box = useRef<HTMLDivElement>(null);
  const trigger = useRef<HTMLButtonElement>(null);
  const asked = useRef(false);

  // 第一次进入：上下文定下来了但用户没选过 → 全屏选择（只弹一次）
  useEffect(() => {
    if (ready && !chosen && !asked.current) {
      asked.current = true;
      openPanel("first");
    }
  }, [ready, chosen, openPanel]);

  // 弹层：点外面 / Esc 关闭
  useEffect(() => {
    if (panel !== "popover") return;
    const onDown = (e: PointerEvent) => {
      if (!box.current?.contains(e.target as Node)) closePanel();
    };
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        closePanel();
        trigger.current?.focus();
      }
    };
    document.addEventListener("pointerdown", onDown);
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("pointerdown", onDown);
      document.removeEventListener("keydown", onKey);
    };
  }, [panel, closePanel]);

  // 全屏时锁住页面滚动
  useEffect(() => {
    if (panel !== "first") return;
    const prev = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    return () => {
      document.body.style.overflow = prev;
    };
  }, [panel]);

  const st = stageOf(stageId, catalog);
  const tb = textbookOf(textbookId, catalog);
  const full = st ? `${st.name}${tb ? ` · ${tb.short} ${shortVolume(tb.volume)}` : ""}` : "";

  if (!ready || !st) {
    return <span className="h-8 w-28 shrink-0 rounded-full shimmer md:w-44" aria-label="正在加载学段" />;
  }

  return (
    <div ref={box} className="relative min-w-0">
      <button
        ref={trigger}
        type="button"
        onClick={() => (panel === "popover" ? closePanel() : openPanel("popover"))}
        aria-haspopup="dialog"
        aria-expanded={panel === "popover"}
        aria-label={`当前：${full}。切换学段或教材`}
        className={cn(
          "flex h-8 max-w-full cursor-pointer items-center gap-1.5 rounded-full border px-3 text-[13px] text-ink transition-colors",
          panel === "popover" ? "border-ink bg-chip" : "border-btn-line bg-panel hover:bg-chip",
        )}
      >
        <span className="size-1.5 shrink-0 rounded-full bg-amber" aria-hidden />
        <span className="truncate md:hidden">{st.name}</span>
        <span className="hidden max-w-[18em] truncate md:inline">{full}</span>
        <svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round" aria-hidden className="shrink-0 text-ink-2">
          <path d="M6 9l6 6 6-6" />
        </svg>
      </button>

      {panel === "popover" && (
        <div
          role="dialog"
          aria-label="切换学段与教材"
          className={cn(
            "panel fixed inset-x-2 top-[60px] z-50 flex max-h-[calc(100dvh-140px)] flex-col overflow-hidden shadow-[0_12px_32px_rgba(22,33,59,0.16)]",
            "md:absolute md:inset-x-auto md:left-0 md:top-[calc(100%+8px)] md:max-h-[min(560px,calc(100dvh-96px))] md:w-[min(860px,calc(100vw-48px))]",
          )}
        >
          <CatalogPanel mode="popover" onClose={closePanel} />
        </div>
      )}

      {/* 全屏选择挂到 body 上：顶栏是 sticky 的层叠上下文，挂在里面会被底部标签栏压住 */}
      {panel === "first" &&
        createPortal(
          <div role="dialog" aria-modal="true" aria-label="选择学段与教材" className="paper-grid fixed inset-0 z-[60] overflow-y-auto text-ink">
            <div className="mx-auto box-border flex min-h-full w-full max-w-[960px] flex-col justify-center px-4 py-8 md:px-6">
              <CatalogPanel mode="first" onClose={closePanel} />
            </div>
          </div>,
          document.body,
        )}
    </div>
  );
}
