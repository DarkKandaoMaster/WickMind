"use client";

// 弹出面板（原型 .mask + .sheet）：kid 奶油底白粗边、teen 深色玻璃（由根上的 .g-kid / .g-teen 决定）。
// open=false 时只是 hidden，不卸载里面的东西（活动产物 iframe 保活：做到一半的题、播放位置都在）。
// 点遮罩空白处 / Esc / 右上角红色叉关闭。手机上全屏。

import { useEffect, type ReactNode } from "react";
import { CloseIcon } from "./icons";
import { cn } from "@/lib/utils";

interface Props {
  open: boolean;
  title?: ReactNode;
  tag?: ReactNode;
  onClose: () => void;
  children: ReactNode;
  /** 固定高（放 iframe 的活动） */
  tall?: boolean;
  narrow?: boolean;
  className?: string;
  label?: string;
}

export function GameSheet({ open, title, tag, onClose, children, tall, narrow, className, label }: Props) {
  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [open, onClose]);

  return (
    <div className="g-mask" hidden={!open} onClick={(e) => e.target === e.currentTarget && onClose()}>
      <div role="dialog" aria-modal="true" aria-label={label ?? (typeof title === "string" ? title : undefined)} className={cn("g-sheet", tall && "tall", narrow && "narrow", className)}>
        {(title || tag) && (
          <h2>
            {title}
            {tag && <span className="g-tag">{tag}</span>}
          </h2>
        )}
        <div className="g-body">{children}</div>
        <button type="button" className="g-close" onClick={onClose} aria-label="关闭" title="关闭">
          <CloseIcon />
        </button>
      </div>
    </div>
  );
}
