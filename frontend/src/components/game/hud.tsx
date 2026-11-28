"use client";

// 顶栏 HUD（原型 .hud）：左侧圆形按钮（返回 / 回家）、中间彩带标题（kid 珊瑚红彩带 / teen 深色玻璃）、右侧星星计数。
// 星星计数变多时弹一下（.bump）。

import { useEffect, useRef, useState, type ReactNode } from "react";
import { StarIcon } from "./icons";
import { cn } from "@/lib/utils";

export function Hud({ children, className }: { children: ReactNode; className?: string }) {
  return <div className={cn("g-hud", className)}>{children}</div>;
}

export function RoundButton({
  label,
  onClick,
  children,
  small,
  disabled,
}: {
  label: string;
  onClick?: () => void;
  children: ReactNode;
  small?: boolean;
  disabled?: boolean;
}) {
  return (
    <button type="button" className={cn("g-round", small && "sm")} aria-label={label} title={label} onClick={onClick} disabled={disabled}>
      {children}
    </button>
  );
}

export function Ribbon({ title, sub, onClick, expanded }: { title: string; sub?: string | null; onClick?: () => void; expanded?: boolean }) {
  const body = (
    <>
      <b>{title}</b>
      {sub && <small>{sub}</small>}
    </>
  );
  if (onClick) {
    return (
      <button type="button" className="g-ribbon" onClick={onClick} aria-haspopup="menu" aria-expanded={expanded}>
        {body}
      </button>
    );
  }
  return <div className="g-ribbon">{body}</div>;
}

export function StarPill({ value, total, small, label = "星星" }: { value: number; total?: number | null; small?: boolean; label?: string }) {
  const prev = useRef(value);
  const [bump, setBump] = useState(0);
  useEffect(() => {
    if (value > prev.current) setBump((b) => b + 1);
    prev.current = value;
  }, [value]);
  return (
    <div key={bump} className={cn("g-pill", small && "sm", bump > 0 && "bump")} aria-label={`${label} ${value}${total ? ` / ${total}` : ""}`} role="status">
      <StarIcon />
      <span>
        {value}
        {total ? `/${total}` : ""}
      </span>
    </div>
  );
}
