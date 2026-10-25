"use client";

// 课堂浮窗的退化页（不支持 Document PiP 时 window.open 打开，360×120）。?id=<课堂 id>

import { Suspense } from "react";
import { useSearchParams } from "next/navigation";
import { PipPopup } from "@/components/live/PipPopup";

function Inner() {
  const id = useSearchParams().get("id");
  return <PipPopup liveId={id} />;
}

export default function LivePipPage() {
  return (
    <Suspense fallback={null}>
      <Inner />
    </Suspense>
  );
}
