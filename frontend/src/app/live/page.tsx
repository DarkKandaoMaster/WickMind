"use client";

// 学生课堂答题页（课堂版方案 §D）。实现在 components/live/StudentLive.tsx；position: fixed 盖满视口，手机优先。

import { StudentLive } from "@/components/live/StudentLive";

export default function LivePage() {
  return <StudentLive />;
}
