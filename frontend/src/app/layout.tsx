import type { Metadata, Viewport } from "next";
import { AppShell } from "@/components/shell/app-shell";
import "./globals.css";

export const metadata: Metadata = {
  title: "WickMind",
  description: "数据结构课程助教：讲义要点、算法演示、练习、编程判题与作业",
};

export const viewport: Viewport = {
  width: "device-width",
  initialScale: 1,
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html lang="zh-CN" suppressHydrationWarning>
      <body className="antialiased">
        {/* 外壳（顶栏 + 点阵底）是 client 组件，layout 本身保持 server */}
        <AppShell>{children}</AppShell>
      </body>
    </html>
  );
}
