"use client";

import { useEffect, useRef } from "react";
import { LayoutPanelTop } from "lucide-react";
import { cn } from "@/lib/utils";
import type { Artifact, WidgetEvent } from "@/lib/api";
import { Badge } from "@/components/ui/badge";

interface Props {
  artifacts: Artifact[];
  activeId: string | null;
  onSelect: (id: string) => void;
  /** 产物里的运行器（练习 / 代码）上报事件时回调；用于写学习记录 */
  onWidgetEvent?: (artifact: Artifact, ev: WidgetEvent) => void;
}

/**
 * 右侧工作区：承载动画 / 练习 / 代码沙盒 / 绘本。
 * 现在只有 html 一种 artifact，用 sandbox iframe 渲染；其余类型的渲染器后续按生成器逐个接入。
 */
export function WorkspacePanel({ artifacts, activeId, onSelect, onWidgetEvent }: Props) {
  const active = artifacts.find((a) => a.id === activeId) ?? null;
  const iframeRef = useRef<HTMLIFrameElement>(null);

  // sandbox iframe 的 origin 是 "null"，只认来自当前 iframe 窗口的消息
  useEffect(() => {
    const handler = (e: MessageEvent) => {
      const data = e.data as Partial<WidgetEvent> | null;
      if (!data || data.type !== "WIDGET_EVENT" || !active) return;
      if (e.source !== iframeRef.current?.contentWindow) return;
      onWidgetEvent?.(active, data as WidgetEvent);
    };
    window.addEventListener("message", handler);
    return () => window.removeEventListener("message", handler);
  }, [active, onWidgetEvent]);

  if (artifacts.length === 0) {
    return (
      <div className="flex h-full flex-col items-center justify-center gap-3 p-8 text-center text-muted-foreground">
        <LayoutPanelTop className="size-10 opacity-40" />
        <p className="text-sm leading-6">
          这里是工作区。
          <br />
          当我为你做动画、练习或代码实验时，会显示在这里。
        </p>
      </div>
    );
  }

  return (
    <div className="flex h-full flex-col">
      <div className="flex gap-2 overflow-x-auto border-b px-3 py-2">
        {artifacts.map((a) => (
          <button
            key={a.id}
            onClick={() => onSelect(a.id)}
            className={cn(
              "shrink-0 rounded-md px-2.5 py-1 text-sm transition-colors",
              a.id === activeId ? "bg-primary text-primary-foreground" : "hover:bg-muted",
            )}
          >
            {a.title}
          </button>
        ))}
      </div>
      <div className="min-h-0 flex-1">{active && <ArtifactView artifact={active} iframeRef={iframeRef} />}</div>
    </div>
  );
}

function ArtifactView({ artifact, iframeRef }: { artifact: Artifact; iframeRef: React.RefObject<HTMLIFrameElement | null> }) {
  if (artifact.kind === "html" && artifact.html) {
    return (
      <iframe
        ref={iframeRef}
        key={artifact.id}
        title={artifact.title}
        srcDoc={artifact.html}
        sandbox="allow-scripts allow-forms allow-modals allow-popups"
        className="size-full border-0 bg-white"
      />
    );
  }
  return (
    <div className="p-6 text-sm text-muted-foreground">
      <Badge variant="outline" className="mr-2">
        {artifact.kind}
      </Badge>
      该类型的渲染器尚未接入。
    </div>
  );
}
