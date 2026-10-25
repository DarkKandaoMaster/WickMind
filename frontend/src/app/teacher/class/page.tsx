"use client";

// /teacher/class: the teacher's current class (useTeacher.classId, remembered in localStorage).
import { useEffect } from "react";
import { ClassView } from "@/components/teacher/class-view";
import { useTeacher } from "@/store/teacher";

export default function CurrentClassPage() {
  const classId = useTeacher((s) => s.classId);
  const load = useTeacher((s) => s.load);
  useEffect(() => {
    void load();
  }, [load]);
  return <ClassView classId={classId} />;
}
