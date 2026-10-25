"use client";

// 老师课堂模式（课堂版方案 §D）。页面本身只套 Suspense（useSearchParams 需要），实现在 components/live/TeacherLive.tsx。
// 课堂页用 position: fixed 盖满视口，不依赖外壳是否给这个路由留了顶栏。

import { Suspense } from "react";
import { TeacherLive } from "@/components/live/TeacherLive";

export default function TeacherLivePage() {
  return (
    <Suspense fallback={null}>
      <TeacherLive />
    </Suspense>
  );
}
