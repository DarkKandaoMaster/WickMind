"use client";

// 复制到剪贴板：navigator.clipboard 只在安全上下文（HTTPS / localhost）里有。
// 公网 2026-10-26 起走 https://47.97.245.232/（Caddy），旧地址 http://…:3000 仍可用但不是安全上下文——
// 那里不显示"复制"按钮，界面退回"选中后 Ctrl C"。服务端渲染时一律当不可用，水合后再按浏览器实际情况显示。

import { useSyncExternalStore } from "react";

function canCopyNow(): boolean {
  return typeof window !== "undefined" && window.isSecureContext && typeof navigator.clipboard?.writeText === "function";
}

const noopSubscribe = () => () => {};

/** 当前页面能不能用剪贴板接口复制（SSR 时 false） */
export function useCanCopy(): boolean {
  return useSyncExternalStore(noopSubscribe, canCopyNow, () => false);
}

/** 复制文字；成功 true，不可用或被拒 false（不抛） */
export async function copyText(text: string): Promise<boolean> {
  if (!canCopyNow()) return false;
  try {
    await navigator.clipboard.writeText(text);
    return true;
  } catch {
    return false;
  }
}
