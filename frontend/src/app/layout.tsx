import type { Metadata, Viewport } from "next";
import { AppShell } from "@/components/shell/app-shell";
import "./globals.css";
import "./game.css";

export const metadata: Metadata = {
  title: "WickMind · 小灯",
  description: "WickMind · 小灯：从小学到大学、按你的教材上课的 AI 学习助教——对话问答、动画演示、绘本、练习、编程与讲义，回答标注教材出处。",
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
