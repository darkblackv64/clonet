"use client";

import type { ReactNode } from "react";
import { usePathname } from "next/navigation";

import { Sidebar, SidebarProvider, SidebarToggle } from "@/components/layout";

const BARE_PREFIXES = ["/login", "/auth"];

function isBarePath(pathname: string | null) {
  if (!pathname) return false;
  return BARE_PREFIXES.some(
    (prefix) => pathname === prefix || pathname.startsWith(`${prefix}/`)
  );
}

export function AppShell({
  children,
  bare: bareProp = false,
}: {
  children: ReactNode;
  bare?: boolean;
}) {
  const pathname = usePathname();
  const bare = bareProp || isBarePath(pathname);

  if (bare) {
    return <>{children}</>;
  }

  return (
    <SidebarProvider>
      <SidebarToggle />
      <Sidebar />
      {children}
    </SidebarProvider>
  );
}
