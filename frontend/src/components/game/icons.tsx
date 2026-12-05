// 游戏风图形素材（照原型 docs/决赛/游戏版原型/index.html 的 <defs>）：星星、打勾、点按小手、入口图标、宝箱、小灯。
// 入口图标按名字取（场景配置 entry.icon / 活动 kind 的默认图标），kid 用彩色实心、teen 用琥珀线条。

import type { ReactNode, SVGProps } from "react";
import { cn } from "@/lib/utils";

export function StarIcon({ on = true, ...p }: { on?: boolean } & SVGProps<SVGSVGElement>) {
  return (
    <svg viewBox="0 0 24 24" aria-hidden {...p}>
      {on ? (
        <>
          <path d="M12 1.8l3.1 6.4 7 .9-5.1 4.9 1.3 7-6.3-3.4-6.3 3.4 1.3-7L1.9 9.1l7-.9z" fill="#FFC93C" stroke="#E9A100" strokeWidth="1.4" strokeLinejoin="round" />
          <path d="M8.5 8.8l1.6-.2" stroke="#fff" strokeWidth="1.6" strokeLinecap="round" opacity=".8" />
        </>
      ) : (
        <path d="M12 1.8l3.1 6.4 7 .9-5.1 4.9 1.3 7-6.3-3.4-6.3 3.4 1.3-7L1.9 9.1l7-.9z" fill="#fff" fillOpacity=".55" stroke="#c9c2b0" strokeWidth="1.4" strokeLinejoin="round" />
      )}
    </svg>
  );
}

export function TickIcon(p: SVGProps<SVGSVGElement>) {
  return (
    <svg viewBox="0 0 40 40" aria-hidden {...p}>
      <circle cx="20" cy="20" r="18" fill="#5CC46B" stroke="#fff" strokeWidth="4" />
      <path d="M12 20.5l5.5 5.5L28.5 15" stroke="#fff" strokeWidth="4.5" fill="none" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  );
}

export function HandIcon(p: SVGProps<SVGSVGElement>) {
  return (
    <svg viewBox="0 0 40 40" aria-hidden {...p}>
      <circle cx="16" cy="12" r="9" fill="#fff" opacity=".55" />
      <path d="M14 30V12a3 3 0 0 1 6 0v9l7 1.6a3 3 0 0 1 2.3 3.4L28 34H17z" fill="#fff" stroke="#5E3A17" strokeWidth="2" strokeLinejoin="round" />
    </svg>
  );
}

export function ChestIcon(p: SVGProps<SVGSVGElement>) {
  return (
    <svg viewBox="0 0 48 48" aria-hidden {...p}>
      <rect x="7" y="20" width="34" height="20" rx="4" fill="#C97A2B" stroke="#8a4f15" strokeWidth="2.5" />
      <path d="M7 23a17 12 0 0 1 34 0z" fill="#E09A45" stroke="#8a4f15" strokeWidth="2.5" />
      <rect x="20.5" y="21" width="7" height="9" rx="2" fill="#FFC93C" stroke="#8a4f15" strokeWidth="2" />
    </svg>
  );
}

/** 彩色入口图标（kid 肥皂泡里用），48×48 */
const KID: Record<string, ReactNode> = {
  puzzle: <path d="M8 14h9a5 5 0 1 1 10 0h9v9a5 5 0 1 1 0 10v9H8z" fill="#5CC46B" stroke="#2d8a3b" strokeWidth="2.5" strokeLinejoin="round" />,
  book: (
    <>
      <path d="M24 12c-5-3-12-3-17-1v26c5-2 12-2 17 1 5-3 12-3 17-1V11c-5-2-12-2-17 1z" fill="#FF7A6B" stroke="#c94a3c" strokeWidth="2.5" strokeLinejoin="round" />
      <path d="M24 12v26" stroke="#c94a3c" strokeWidth="2.5" />
    </>
  ),
  question: (
    <>
      <circle cx="24" cy="24" r="17" fill="#4FB3FF" stroke="#1f7fca" strokeWidth="2.5" />
      <path d="M18.5 19a5.5 5.5 0 1 1 7.5 5.1c-1.3.6-2 1.4-2 2.9v1.5" stroke="#fff" strokeWidth="3.5" fill="none" strokeLinecap="round" />
      <circle cx="24" cy="34" r="2.3" fill="#fff" />
    </>
  ),
  play: (
    <>
      <circle cx="24" cy="24" r="17" fill="#B36BFF" stroke="#8446cc" strokeWidth="2.5" />
      <path d="M20 16.5v15l12-7.5z" fill="#fff" strokeLinejoin="round" />
    </>
  ),
  code: (
    <>
      <rect x="6" y="10" width="36" height="28" rx="6" fill="#2B2340" stroke="#120d1e" strokeWidth="2.5" />
      <path d="M17 19l-5 5 5 5M31 19l5 5-5 5M26 17l-4 14" stroke="#FFC93C" strokeWidth="3" fill="none" strokeLinecap="round" strokeLinejoin="round" />
    </>
  ),
  board: (
    <>
      <rect x="7" y="9" width="34" height="24" rx="4" fill="#C97A2B" stroke="#8a4f15" strokeWidth="2.5" />
      <rect x="11" y="13" width="26" height="16" rx="2" fill="#FFF1C2" />
      <path d="M15 18h18M15 23h12" stroke="#8a4f15" strokeWidth="2.5" strokeLinecap="round" />
      <path d="M17 33l-3 7M31 33l3 7" stroke="#8a4f15" strokeWidth="3" strokeLinecap="round" />
    </>
  ),
  file: (
    <>
      <path d="M12 6h17l9 9v27H12z" fill="#fff" stroke="#4FB3FF" strokeWidth="2.5" strokeLinejoin="round" />
      <path d="M29 6v9h9" fill="#dff1ff" stroke="#4FB3FF" strokeWidth="2.5" strokeLinejoin="round" />
      <path d="M17 24h14M17 30h14M17 36h9" stroke="#4FB3FF" strokeWidth="2.5" strokeLinecap="round" />
    </>
  ),
  mic: (
    <>
      <circle cx="24" cy="24" r="17" fill="#FFC93C" stroke="#E9A100" strokeWidth="2.5" />
      <rect x="20" y="13" width="8" height="15" rx="4" fill="#2B2340" />
      <path d="M16 23a8 8 0 0 0 16 0M24 31v5" stroke="#2B2340" strokeWidth="2.5" fill="none" strokeLinecap="round" />
    </>
  ),
  map: (
    <>
      <path d="M6 12l11-4 14 4 11-4v28l-11 4-14-4-11 4z" fill="#5CC46B" stroke="#2d8a3b" strokeWidth="2.5" strokeLinejoin="round" />
      <path d="M17 8v28M31 12v28" stroke="#2d8a3b" strokeWidth="2.5" />
      <path d="M11 28c4-6 9 2 13-4s8 0 12-6" stroke="#fff" strokeWidth="2.5" strokeDasharray="3 3" fill="none" strokeLinecap="round" />
    </>
  ),
  star: <path d="M24 5l5.6 11.6 12.6 1.7-9.2 8.9 2.3 12.6L24 33.7l-11.3 6.1 2.3-12.6-9.2-8.9 12.6-1.7z" fill="#FFC93C" stroke="#E9A100" strokeWidth="2.5" strokeLinejoin="round" />,
  trophy: (
    <>
      <path d="M15 8h18v10a9 9 0 0 1-18 0z" fill="#FFC93C" stroke="#E9A100" strokeWidth="2.5" strokeLinejoin="round" />
      <path d="M15 11H8a6 6 0 0 0 7 8M33 11h7a6 6 0 0 1-7 8" stroke="#E9A100" strokeWidth="2.5" fill="none" />
      <path d="M24 27v6M16 40h16l-2-7H18z" fill="#C97A2B" stroke="#8a4f15" strokeWidth="2.5" strokeLinejoin="round" />
    </>
  ),
  planet: (
    <>
      <circle cx="24" cy="24" r="12" fill="#B36BFF" stroke="#8446cc" strokeWidth="2.5" />
      <ellipse cx="24" cy="24" rx="20" ry="6" fill="none" stroke="#FFC93C" strokeWidth="3" transform="rotate(-20 24 24)" />
      <circle cx="40" cy="9" r="2.5" fill="#FFC93C" />
      <circle cx="8" cy="39" r="2" fill="#4FB3FF" />
    </>
  ),
  tree: (
    <>
      <path d="M24 10v8M24 18l-10 10M24 18l10 10" stroke="#2d8a3b" strokeWidth="3" fill="none" strokeLinecap="round" />
      <circle cx="24" cy="10" r="5" fill="#FFC93C" stroke="#E9A100" strokeWidth="2" />
      <circle cx="14" cy="32" r="5" fill="#5CC46B" stroke="#2d8a3b" strokeWidth="2" />
      <circle cx="34" cy="32" r="5" fill="#4FB3FF" stroke="#1f7fca" strokeWidth="2" />
    </>
  ),
};

/** 线条入口图标（teen 玻璃药丸里用），24×24，琥珀浅色 */
const TEEN: Record<string, ReactNode> = {
  puzzle: <path d="M4 7h4.5a2.5 2.5 0 1 1 5 0H18v4.5a2.5 2.5 0 1 1 0 5V21H4z" fill="none" />,
  book: (
    <>
      <path d="M12 6c-2.5-1.5-6-1.5-8.5-.5v13c2.5-1 6-1 8.5.5 2.5-1.5 6-1.5 8.5-.5v-13c-2.5-1-6-1-8.5.5z" fill="none" />
      <path d="M12 6v13" />
    </>
  ),
  question: (
    <>
      <rect x="4" y="3.5" width="16" height="17" rx="3" fill="none" />
      <path d="M8 9h8M8 13h5" />
    </>
  ),
  play: (
    <>
      <circle cx="12" cy="12" r="9" fill="none" />
      <path d="M10 8.5v7l6-3.5z" fill="currentColor" stroke="none" />
    </>
  ),
  code: <path d="M8.5 7 3.5 12l5 5M15.5 7l5 5-5 5" fill="none" />,
  board: (
    <>
      <rect x="3.5" y="4" width="17" height="12" rx="2" fill="none" />
      <path d="M7 8h10M7 12h6M8 16l-2 4M16 16l2 4" />
    </>
  ),
  file: (
    <>
      <path d="M6 3h8l4 4v14H6z" fill="none" />
      <path d="M9 12h6M9 16h6" />
    </>
  ),
  tree: (
    <>
      <path d="M12 4v5M12 9 6 15M12 9l6 6" fill="none" />
      <circle cx="12" cy="4" r="2.4" fill="currentColor" stroke="none" />
      <circle cx="6" cy="16.5" r="2.4" fill="currentColor" stroke="none" />
      <circle cx="18" cy="16.5" r="2.4" fill="currentColor" stroke="none" />
    </>
  ),
  mic: (
    <>
      <rect x="9" y="3" width="6" height="11" rx="3" fill="none" />
      <path d="M5.5 11a6.5 6.5 0 0 0 13 0M12 17.5V21" fill="none" />
    </>
  ),
  map: <path d="M3 6l6-2 6 2 6-2v14l-6 2-6-2-6 2zM9 4v14M15 6v14" fill="none" />,
  star: <path d="M12 2.8l2.7 5.6 6.1.8-4.5 4.3 1.1 6.1L12 16.7l-5.4 2.9 1.1-6.1-4.5-4.3 6.1-.8z" fill="none" />,
  trophy: <path d="M7.5 4h9v5a4.5 4.5 0 0 1-9 0zM7.5 5.5H4a3 3 0 0 0 3.5 4M16.5 5.5H20a3 3 0 0 1-3.5 4M12 13.5V17M8 20.5h8l-1-3.5H9z" fill="none" />,
  planet: (
    <>
      <circle cx="12" cy="12" r="5.5" fill="none" />
      <ellipse cx="12" cy="12" rx="10" ry="3" fill="none" transform="rotate(-20 12 12)" />
    </>
  ),
};

/** 入口图标：kid = 48 视框彩色；teen = 24 视框琥珀线条 */
export function EntryIcon({ name, teen, className }: { name?: string | null; teen?: boolean; className?: string }) {
  const key = name && (teen ? TEEN[name] : KID[name]) ? name : "star";
  if (teen) {
    return (
      <svg viewBox="0 0 24 24" className={className} aria-hidden stroke="#FFC870" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" color="#FFC870">
        {TEEN[key]}
      </svg>
    );
  }
  return (
    <svg viewBox="0 0 48 48" className={className} aria-hidden>
      {KID[key]}
    </svg>
  );
}

/** 场景里的小灯（与 components/mascot.tsx 同一造型；.flame 摇曳、.mouth 说话时张合） */
export function LampFigure({ className }: { className?: string }) {
  return (
    <svg viewBox="0 0 64 64" className={className} aria-hidden>
      <g className="flame">
        <path d="M32 6C43 19 50 27 50 38a18 18 0 0 1-36 0C14 27 21 19 32 6Z" fill="#F5AE39" />
        <path d="M32 18c6 8 10 13 10 20a10 10 0 0 1-20 0c0-7 4-12 10-20Z" fill="#FFE196" />
        <circle cx="25.5" cy="36.5" r="2.7" fill="#392A1E" />
        <circle cx="38.5" cy="36.5" r="2.7" fill="#392A1E" />
        <circle cx="24.6" cy="35.6" r=".9" fill="#fff" />
        <circle cx="37.6" cy="35.6" r=".9" fill="#fff" />
        <circle cx="21.5" cy="41" r="2.2" fill="#FF8A66" opacity=".55" />
        <circle cx="42.5" cy="41" r="2.2" fill="#FF8A66" opacity=".55" />
        <ellipse className="mouth" cx="32" cy="44.3" rx="3.4" ry="2.4" fill="#392A1E" />
      </g>
      <rect x="25" y="53" width="14" height="5" rx="2.5" fill="#16213B" />
      <rect x="20" y="57" width="24" height="4" rx="2" fill="#3B4760" />
    </svg>
  );
}

const STROKE = { fill: "none", stroke: "currentColor", strokeWidth: 3, strokeLinecap: "round" as const, strokeLinejoin: "round" as const };

export function BackIcon() {
  return (
    <svg viewBox="0 0 24 24" aria-hidden {...STROKE}>
      <path d="M15 5l-7 7 7 7" />
    </svg>
  );
}
export function NextIcon() {
  return (
    <svg viewBox="0 0 24 24" aria-hidden {...STROKE}>
      <path d="M9 5l7 7-7 7" />
    </svg>
  );
}
export function HomeIcon() {
  return (
    <svg viewBox="0 0 24 24" aria-hidden {...STROKE} strokeWidth={2.6}>
      <path d="M3.5 11L12 4l8.5 7" />
      <path d="M6 10v10h12V10" />
    </svg>
  );
}
export function CloseIcon() {
  return (
    <svg viewBox="0 0 24 24" aria-hidden>
      <path d="M6 6l12 12M18 6 6 18" stroke="#fff" strokeWidth="3.5" strokeLinecap="round" />
    </svg>
  );
}
export function MicIcon({ className }: { className?: string }) {
  return (
    <svg viewBox="0 0 24 24" className={cn(className)} aria-hidden>
      <rect x="9" y="3" width="6" height="11" rx="3" fill="currentColor" />
      <path d="M5.5 11a6.5 6.5 0 0 0 13 0M12 17.5V21" stroke="currentColor" strokeWidth="2" fill="none" strokeLinecap="round" />
    </svg>
  );
}
export function SpeakerIcon({ className }: { className?: string }) {
  return (
    <svg viewBox="0 0 24 24" className={className} aria-hidden>
      <path d="M4 9h4l5-4v14l-5-4H4z" fill="currentColor" />
      <path d="M16.5 8.5a5 5 0 0 1 0 7M19 6a8.5 8.5 0 0 1 0 12" stroke="currentColor" strokeWidth="2" fill="none" strokeLinecap="round" />
    </svg>
  );
}
/** 打字问小灯（键盘） */
export function KeyboardIcon({ className }: { className?: string }) {
  return (
    <svg viewBox="0 0 24 24" className={className} aria-hidden>
      <rect x="2.5" y="6" width="19" height="12.5" rx="3" fill="none" stroke="currentColor" strokeWidth="2" />
      <path d="M6.5 10h.01M10 10h.01M13.5 10h.01M17 10h.01M6.5 13.6h.01M17 13.6h.01" stroke="currentColor" strokeWidth="2.4" strokeLinecap="round" />
      <path d="M9.5 14.6h5" stroke="currentColor" strokeWidth="2" strokeLinecap="round" />
    </svg>
  );
}
/** 和小灯通话（听筒） */
export function PhoneIcon({ className }: { className?: string }) {
  return (
    <svg viewBox="0 0 24 24" className={className} aria-hidden>
      <path
        d="M6.6 3.5h2.6l1.4 4.2-2 1.4a11.5 11.5 0 0 0 6.3 6.3l1.4-2 4.2 1.4v2.6a2.2 2.2 0 0 1-2.4 2.2A16.5 16.5 0 0 1 4.4 5.9 2.2 2.2 0 0 1 6.6 3.5z"
        fill="currentColor"
      />
    </svg>
  );
}
/** 历史对话（带箭头的钟） */
export function HistoryIcon({ className }: { className?: string }) {
  return (
    <svg viewBox="0 0 24 24" className={className} aria-hidden>
      <path d="M4.5 12a7.5 7.5 0 1 0 2.2-5.3" stroke="currentColor" strokeWidth="2.2" fill="none" strokeLinecap="round" />
      <path d="M4 4v4h4" stroke="currentColor" strokeWidth="2.2" fill="none" strokeLinecap="round" strokeLinejoin="round" />
      <path d="M12 8v4.3l2.8 1.8" stroke="currentColor" strokeWidth="2.2" fill="none" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  );
}
/** 新对话（加号） */
export function PlusIcon({ className }: { className?: string }) {
  return (
    <svg viewBox="0 0 24 24" className={className} aria-hidden>
      <path d="M12 5v14M5 12h14" stroke="currentColor" strokeWidth="3" fill="none" strokeLinecap="round" />
    </svg>
  );
}
/** 发送（向上的箭头） */
export function SendIcon({ className }: { className?: string }) {
  return (
    <svg viewBox="0 0 24 24" className={className} aria-hidden>
      <path d="M12 19V6M6 11.5 12 5.5l6 6" stroke="currentColor" strokeWidth="3" fill="none" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  );
}
