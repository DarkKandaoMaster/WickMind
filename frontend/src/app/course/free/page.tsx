"use client";

// /course/free?tb=<教材>&lesson=<课>：教材里"暂未收录"的课（没有知识点）。
// K12（profile.scene_style 有值）= 通用场景页（components/game/free-scene-view.tsx，只有"问小灯"）；
// 大学没有这种入口（lib/lesson.ts 的 openFreeLesson 对大学仍走 /chat 自由提问），误入就回目录。
// 静态段 free 优先于 /course/[topicId]；app-shell 按 /course/ 前缀把它当游戏页整屏接管。

import { Suspense, useEffect } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { useGameStyle } from "@/components/game/stage";
import { FreeLessonView } from "@/components/game/free-scene-view";
import { useLearning } from "@/store/learning";

export default function FreeLessonPage() {
  return (
    <Suspense fallback={null}>
      <FreeSwitch />
    </Suspense>
  );
}

function FreeSwitch() {
  const gameStyle = useGameStyle();
  const settled = useLearning((s) => (s.ready && !!s.profile) || !!s.error);
  const search = useSearchParams();
  const router = useRouter();
  useEffect(() => {
    if (settled && !gameStyle) router.replace("/course");
  }, [settled, gameStyle, router]);
  if (!gameStyle) return null;
  return <FreeLessonView key={`${search.get("tb") ?? ""}|${search.get("lesson") ?? ""}`} gameStyle={gameStyle} />;
}
