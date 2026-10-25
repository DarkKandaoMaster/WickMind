"use client";

// Class page for a specific class: /teacher/class/<id>. Layout lives in components/teacher/class-view.tsx.
import { use } from "react";
import { ClassView } from "@/components/teacher/class-view";

export default function ClassPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = use(params);
  return <ClassView classId={id} />;
}
