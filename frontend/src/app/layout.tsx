import type { Metadata } from "next";
import { AppShell } from "@/components/shell/app-shell";
import "./globals.css";

export const metadata: Metadata = {
  title: "WickMind",
  description: "多模态人工智能通识课教学助手",
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html lang="zh-CN" suppressHydrationWarning>
      <body className="antialiased">
        {/* 外壳（侧边栏 + data-theme）是 client 组件，layout 本身保持 server */}
        <AppShell>{children}</AppShell>
      </body>
    </html>
  );
}
