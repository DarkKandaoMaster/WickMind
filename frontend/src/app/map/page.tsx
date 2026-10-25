// /map is merged into /progress (middleware already 302s; this is the fallback).
import { redirect } from "next/navigation";

export default function MapPage() {
  redirect("/progress");
}
