import type { Metadata } from "next";

import "./globals.css";

export const metadata: Metadata = {
  title: "Clonett",
  description: "AI-powered sales assistant for managing pipelines, deals, follow-ups, and meetings",
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html lang="en">
      <body className="antialiased bg-[var(--bg-primary)]">{children}</body>
    </html>
  );
}
