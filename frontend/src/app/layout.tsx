import type { Metadata } from "next";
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
      <body className="antialiased">{children}</body>
    </html>
  );
}
