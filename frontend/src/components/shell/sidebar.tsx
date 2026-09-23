"use client";

// 侧边栏（280px）：品牌标记 → 新对话 → 学段选择器 → 会话列表 → 学习记录 / 账号。
// 学段选择器在课程包只有一个 profile 时不渲染（将来的数据结构版）。

import { useCallback, useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { BarChart3, PanelLeftClose, Plus, User } from "lucide-react";
import { api, type Mastery } from "@/lib/api";
import { Mascot } from "@/components/mascot";
import { useProfile } from "@/store/profile";
import { useSessions } from "@/store/sessions";
import { useShell } from "@/store/shell";
import { cn } from "@/lib/utils";
import { ProfileSelect } from "./profile-select";
import { SessionList } from "./session-list";
import { LearnerDrawer } from "./learner-drawer";

export function Sidebar() {
  const router = useRouter();
  const toggle = useShell((s) => s.toggle);
  const pack = useProfile((s) => s.pack);
  const profileId = useProfile((s) => s.profileId);
  const [drawerOpen, setDrawerOpen] = useState(false);
  // 一次拉全部学段的掌握度（每条带 profile_id），抽屉里再按学段过滤
  const [mastery, setMastery] = useState<Mastery[]>([]);

  const reloadMastery = useCallback(async () => {
    try {
      setMastery(await api.mastery());
    } catch {
      setMastery([]); // 学习记录拉不到不影响用
    }
  }, []);

  useEffect(() => {
    void reloadMastery();
  }, [reloadMastery]);

  const ring = mastery.filter((m) => m.profile_id === profileId);
  const avg = ring.length ? ring.reduce((n, m) => n + m.score, 0) / ring.length : 0;

  return (
    <aside className="relative flex h-dvh w-[280px] shrink-0 flex-col overflow-hidden border-r bg-card">
      {/* 品牌标记 */}
      <div className="flex items-center gap-2 py-[14px] pl-[14px] pr-[10px] pb-1">
        <Mascot size={20} />
        <span className="text-[15px] font-semibold">WickMind</span>
        <span className="flex-1" />
        <button
          type="button"
          onClick={toggle}
          aria-label="收起侧边栏"
          title="收起侧边栏"
          className="flex size-7 items-center justify-center rounded-md text-muted-foreground transition-colors hover:bg-muted hover:text-foreground"
        >
          <PanelLeftClose className="size-[17px]" aria-hidden />
        </button>
      </div>

      {/* 新对话 */}
      <div className="px-3 pt-1.5">
        <button
          type="button"
          onClick={() => {
            setDrawerOpen(false);
            router.push("/");
          }}
          className="flex h-10 w-full items-center gap-2 rounded-lg border bg-card px-3 text-left text-[14px] font-medium shadow-card transition-colors hover:bg-muted"
        >
          <Plus className="size-4" aria-hidden />
          新对话
        </button>
      </div>

      {/* 学段选择器：单学段课程包直接隐藏 */}
      {(pack?.profiles.length ?? 0) > 1 && (
        <div className="px-3 pt-4">
          <div className="px-0.5 pb-1.5 text-[12px] text-muted-foreground">当前学段</div>
          <ProfileSelect />
        </div>
      )}

      {/* 会话列表 */}
      <SessionList />

      {/* 底部：学习记录 + 账号 */}
      <div className="shrink-0 border-t p-2">
        <button
          type="button"
          onClick={() => {
            if (!drawerOpen) void reloadMastery();
            setDrawerOpen((v) => !v);
          }}
          aria-expanded={drawerOpen}
          data-learner-toggle=""
          className={cn(
            "flex h-10 w-full items-center gap-[9px] rounded-lg px-2.5 text-left transition-colors hover:bg-muted",
            drawerOpen && "bg-muted",
          )}
        >
          <BarChart3 className={cn("size-[17px]", drawerOpen ? "text-foreground" : "text-foreground-2")} aria-hidden />
          <span className={cn("flex-1 text-[14px]", drawerOpen && "font-semibold")}>学习记录</span>
          <MasteryRing value={avg} />
        </button>
        <div className="flex h-12 items-center gap-[9px] px-2.5 py-1">
          <span className="flex size-7 shrink-0 items-center justify-center rounded-full bg-muted">
            <User className="size-[15px] text-muted-foreground" aria-hidden />
          </span>
          <span className="min-w-0 flex-1">
            <span className="block text-[14px] leading-[1.3]">本地使用</span>
            <span className="block text-[12px] leading-[1.3] text-muted-foreground">未登录</span>
          </span>
        </div>
      </div>

      {drawerOpen && (
        <LearnerDrawer
          mastery={mastery}
          onClose={() => setDrawerOpen(false)}
          onReload={reloadMastery}
          onStart={(text, pid) => {
            setDrawerOpen(false);
            void startFromSuggestion(router, text, pid);
          }}
        />
      )}
    </aside>
  );
}

/** 侧边栏"学习记录"行右侧的小环：当前学段的平均掌握度 */
function MasteryRing({ value }: { value: number }) {
  const c = 2 * Math.PI * 7.5;
  return (
    <svg width="20" height="20" viewBox="0 0 20 20" role="img" className="shrink-0">
      <title>{`当前学段平均掌握度 ${Math.round(Math.max(0, Math.min(1, value)) * 100)}%`}</title>
      <circle cx="10" cy="10" r="7.5" fill="none" stroke="var(--border)" strokeWidth="2.6" />
      <circle
        cx="10"
        cy="10"
        r="7.5"
        fill="none"
        stroke="var(--primary)"
        strokeWidth="2.6"
        strokeLinecap="butt"
        strokeDasharray={`${(c * Math.max(0, Math.min(1, value))).toFixed(1)} ${c.toFixed(1)}`}
        opacity={value > 0 ? 1 : 0}
        transform="rotate(-90 10 10)"
      />
    </svg>
  );
}

/** 抽屉里的建议：用该学段新建会话，建议文案作为首条消息带过去 */
async function startFromSuggestion(router: ReturnType<typeof useRouter>, text: string, profileId: string) {
  try {
    const s = await useSessions.getState().create(profileId);
    useSessions.getState().setPending(s.id, text);
    router.push(`/chat/${s.id}`);
  } catch {
    /* 建会话失败：留在原页面 */
  }
}
