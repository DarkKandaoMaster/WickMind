"use client";

// "学段 · 教材"入口，点开是选择面板弹层。手机：顶栏里的胶囊（只显示学段名）；768～1279 图标栏：一个方形图标钮；≥ 1280 侧边栏：两行小卡（学段名 / 教材）。弹层在桌面向右开。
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
    return <span className="h-8 w-28 shrink-0 rounded-full shimmer md:size-10 md:rounded-lg xl:h-[52px] xl:w-full" aria-label="正在加载学段" />;
  }

  return (
    <div ref={box} className="relative min-w-0 xl:w-full">
      <button
        ref={trigger}
        type="button"
        onClick={() => (panel === "popover" ? closePanel() : openPanel("popover"))}
        aria-haspopup="dialog"
        aria-expanded={panel === "popover"}
        aria-label={`当前：${full}。切换学段或教材`}
        className={cn(
          "flex h-8 max-w-full cursor-pointer items-center gap-1.5 rounded-full border px-3 text-[13px] text-ink transition-colors",
          "md:size-10 md:justify-center md:rounded-lg md:px-0 xl:h-auto xl:w-full xl:justify-start xl:gap-2.5 xl:px-3 xl:py-2",
          panel === "popover" ? "border-brand bg-brand-soft" : "border-btn-line bg-panel hover:bg-chip",
        )}
        title={full}
      >
        <span className="size-1.5 shrink-0 rounded-full bg-amber md:hidden" aria-hidden />
        <span className="truncate md:hidden">{st.name}</span>
        {/* 图标栏 / 侧边栏：书本图标（琥珀浅底） */}
        <span className="hidden size-7 shrink-0 items-center justify-center rounded-md bg-amber-soft text-amber-deep md:flex" aria-hidden>
          <svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
            <path d="M12 7v14" />
            <path d="M3 18a1 1 0 0 1-1-1V4a1 1 0 0 1 1-1h5a4 4 0 0 1 4 4 4 4 0 0 1 4-4h5a1 1 0 0 1 1 1v13a1 1 0 0 1-1 1h-6a3 3 0 0 0-3 3 3 3 0 0 0-3-3z" />
          </svg>
        </span>
        <span className="hidden min-w-0 flex-1 flex-col text-left xl:flex">
          <span className="truncate text-[13px] font-bold leading-[1.4]">{st.name}</span>
          {tb && <span className="truncate text-[12px] leading-[1.4] text-ink-2">{`${tb.short} ${shortVolume(tb.volume)}`}</span>}
        </span>
        <svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round" aria-hidden className="shrink-0 text-ink-2 md:hidden xl:block">
          <path d="M6 9l6 6 6-6" />
        </svg>
      </button>

      {panel === "popover" && (
        <div
          role="dialog"
          aria-label="切换学段与教材"
          className={cn(
            "panel fixed inset-x-2 top-[60px] z-50 flex max-h-[calc(100dvh-140px)] flex-col overflow-hidden shadow-[0_12px_32px_rgba(22,33,59,0.16)]",
            "md:absolute md:inset-x-auto md:left-[calc(100%+12px)] md:top-0 md:max-h-[min(560px,calc(100dvh-96px))] md:w-[min(860px,calc(100vw-100px))] xl:w-[min(860px,calc(100vw-260px))]",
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
