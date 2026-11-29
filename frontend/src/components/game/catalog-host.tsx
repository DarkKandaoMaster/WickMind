"use client";

// 游戏页上的"学段 · 教材"选择面板（游戏页不套导航外壳，顶栏里的 StageChip 不在，面板由这里挂）：
// 首页的"换学段 / 教材"按钮、账号菜单都调 useCatalog.openPanel()；第一次进入（没选过学段）整屏弹出（first，不能点外面关）。
// 画风跟当前页面：kid 奶油面板 + 白粗边 + 彩色学段卡 + 彩色书封；teen 深色玻璃 + 琥珀。样式在 ./catalog-panel.css（gc- 开头）。
// 选择逻辑与方格纸面板（components/catalog/catalog-panel.tsx，大学页面仍用它）共用 useCatalogPicker：
// 一屏从上到下 ① 选学段 → ② 选版本（只有一个版本的学段不出这一步）→ ③ 选一本书；点书 = 换学段 + 教材并关面板。

import { useEffect, useRef } from "react";
import { useCatalogPicker } from "@/components/catalog/catalog-panel";
import { CloseIcon, EntryIcon, LampFigure, TickIcon } from "@/components/game/icons";
import type { SceneStyle } from "@/lib/game";
import { cn } from "@/lib/utils";
import { shortVolume, useCatalog } from "@/store/catalog";
import { useLearning } from "@/store/learning";
import "./catalog-panel.css";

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
      className={cn("gc-mask", gameStyle, panel === "first" && "first")}
      onClick={(e) => panel === "popover" && e.target === e.currentTarget && closePanel()}
    >
      <GameCatalogPanel gameStyle={gameStyle} mode={panel} onClose={closePanel} />
    </div>
  );
}

/** 学段卡的图标（按学段顺序；teen 图标集没有 map） */
const STAGE_ICONS: Record<SceneStyle, string[]> = { kid: ["book", "map", "planet", "tree"], teen: ["book", "board", "planet", "tree"] };

function GameCatalogPanel({ gameStyle, mode, onClose }: { gameStyle: SceneStyle; mode: "popover" | "first"; onClose: () => void }) {
  const { catalog, fallback, currentStage, currentTb, stage, groups, group, setSeries, pickStage, commit, defaultStage, pickDefault } =
    useCatalogPicker(onClose);
  const first = mode === "first";
  const teen = gameStyle === "teen";
  const icons = STAGE_ICONS[gameStyle];
  const bookStep = groups.length > 1 ? 3 : 2;

  return (
    <div role="dialog" aria-modal="true" aria-label={first ? "选择学段与教材" : "切换学段与教材"} className={cn("gc-sheet", gameStyle, first && "first")}>
      {!first && (
        <button type="button" className="gc-close" aria-label="关闭" onClick={onClose}>
          <CloseIcon />
        </button>
      )}

      <header className="gc-head">
        <LampFigure className="gc-lamp" />
        <div className="gc-say">
          <b>{first ? "你在哪个学段？用的是哪本教材？" : "换个学段或教材"}</b>
          <small>
            {first
              ? "选好以后，闯关地图、讲解深浅和练习都按这本教材来；之后在首页随时能换。"
              : "点一本书就换过去，之前闯过的关和星星都还在。"}
          </small>
        </div>
      </header>

      <div className="gc-body">
        <section className="gc-sec" aria-label="学段">
          <h3>
            <i>1</i>选学段
          </h3>
          <div className="gc-stages" role="radiogroup" aria-label="学段">
            {catalog.stages.map((s, i) => {
              const on = s.id === stage?.id;
              return (
                <button
                  key={s.id}
                  type="button"
                  role="radio"
                  aria-checked={on}
                  onClick={() => pickStage(s.id)}
                  className={cn("gc-stage", `t${i % 4}`, on && "on")}
                >
                  <span className="emb" aria-hidden>
                    <EntryIcon name={icons[i % icons.length]} teen={teen} />
                  </span>
                  <span className="txt">
                    <b>{s.name}</b>
                    <small>{s.grades}</small>
                  </span>
                  {!first && s.id === currentStage && <span className="now">当前</span>}
                  {on && <TickIcon className="tick" />}
                </button>
              );
            })}
          </div>
        </section>

        {groups.length > 1 && (
          <section className="gc-sec" aria-label="版本">
            <h3>
              <i>2</i>选版本
            </h3>
            <div className="gc-series">
              {groups.map((g) => {
                const on = g.short === group?.short;
                return (
                  <button key={g.short} type="button" aria-pressed={on} onClick={() => setSeries(g.short)} className={cn("gc-chip", on && "on")}>
                    {g.short}
                    <small>{g.items.length} 册</small>
                  </button>
                );
              })}
            </div>
          </section>
        )}

        <section className="gc-sec" aria-label="教材">
          <h3>
            <i>{bookStep}</i>选一本书
            {group && <small>{group.publisher || group.series}</small>}
          </h3>
          {group ? (
            <div className="gc-books">
              {group.items.map((tb, i) => {
                const on = !first && tb.id === currentTb;   // 第一次进入还没选过，不标"在用"
                return (
                  <button
                    key={tb.id}
                    type="button"
                    onClick={() => commit(tb)}
                    aria-label={`${tb.short} ${tb.volume} ${tb.title}${on ? "（正在用）" : ""}`}
                    className={cn("gc-book", on && "on")}
                  >
                    <span className={cn("cover", `c${i % 5}`)} aria-hidden>
                      <span className="short">{tb.short}</span>
                      <span className="title">{tb.title || tb.volume}</span>
                      {tb.volume && <span className="vol">{shortVolume(tb.volume)}</span>}
                      {on && <span className="now">在用</span>}
                    </span>
                    <span className="meta">
                      <b>{tb.volume}</b>
                      <small>
                        {tb.lessons} 课 · 已收录 {tb.mapped_lessons}
                      </small>
                    </span>
                  </button>
                );
              })}
            </div>
          ) : (
            <div className="gc-empty">
              <p>{fallback ? "教材目录还没加载出来，可以先只选学段。" : "这个学段还没有收录教材，可以先按学段进入。"}</p>
              <button type="button" className="gc-go" onClick={() => commit(null)}>
                就用{stage?.name ?? "这个学段"}
              </button>
            </div>
          )}
        </section>
      </div>

      {first && defaultStage && (
        <footer className="gc-foot">
          还不确定？
          <button type="button" className="gc-ghost" onClick={pickDefault}>
            先用默认（{defaultStage.name}）
          </button>
        </footer>
      )}
    </div>
  );
}
