"use client";

// 会话列表：按 今天 / 昨天 / 7 天内 / 更早 分组，滚到底由 IntersectionObserver 自动翻页。

import { useEffect, useRef } from "react";
import { usePathname } from "next/navigation";
import { GROUP_LABEL, groupSessions, useSessions } from "@/store/sessions";
import { SessionRow } from "./session-row";

export function SessionList() {
  const items = useSessions((s) => s.items);
  const loading = useSessions((s) => s.loading);
  const loaded = useSessions((s) => s.loaded);
  const nextCursor = useSessions((s) => s.nextCursor);
  const error = useSessions((s) => s.error);
  const load = useSessions((s) => s.load);
  const loadMore = useSessions((s) => s.loadMore);
  const pathname = usePathname();
  const activeId = pathname?.startsWith("/chat/") ? pathname.slice("/chat/".length) : null;
  const sentinel = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const el = sentinel.current;
    if (!el || !nextCursor) return;
    const io = new IntersectionObserver((entries) => entries[0]?.isIntersecting && void loadMore(), { rootMargin: "120px" });
    io.observe(el);
    return () => io.disconnect();
  }, [nextCursor, loadMore, items.length]);

  const groups = groupSessions(items);

  return (
    <div className="min-h-0 flex-1 overflow-y-auto px-2 pt-1.5">
      {groups.map((g) => (
        <div key={g.key}>
          <div className="px-2 pb-1 pt-2.5 text-[12px] text-muted-foreground">{GROUP_LABEL[g.key]}</div>
          {g.items.map((s) => (
            <SessionRow key={s.id} session={s} active={s.id === activeId} />
          ))}
        </div>
      ))}

      {/* 拉列表失败时别谎报"还没有对话" */}
      {error && items.length === 0 && !loading && (
        <div className="px-2 pt-3 text-[12px] leading-[1.6] text-muted-foreground">
          <p className="text-danger">会话列表加载失败</p>
          <button type="button" onClick={() => void load()} className="mt-0.5 underline underline-offset-2 hover:text-foreground">
            重试
          </button>
        </div>
      )}

      {loaded && !error && items.length === 0 && !loading && (
        <p className="px-2 pt-3 text-[12px] text-muted-foreground">还没有对话</p>
      )}

      {/* 哨兵：有下一页时滚到这里自动加载 */}
      {nextCursor && <div ref={sentinel} className="h-px" />}

      {loading && (
        <div className="flex flex-col gap-2 px-2 pb-2 pt-2.5">
          <div className="h-2.5 w-[78%] rounded-full shimmer" />
          <div className="h-2.5 w-[56%] rounded-full shimmer" />
          <div className="pt-0.5 text-[12px] text-muted-foreground">正在加载更早的会话…</div>
        </div>
      )}

      {!loading && !nextCursor && items.length > 0 && <p className="px-2 pb-2 pt-2.5 text-[12px] text-muted-foreground">没有更多了</p>}
    </div>
  );
}
