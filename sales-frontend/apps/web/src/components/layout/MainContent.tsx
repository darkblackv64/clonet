"use client";

import type { ReactNode } from "react";

import { cn } from "@/lib/utils";

import { useSidebar } from "./SidebarContext";

interface MainContentProps {
  children: ReactNode;
  className?: string;
}

export function MainContent({ children, className }: MainContentProps) {
  const { isExpanded, isMobile, isTablet } = useSidebar();

  // Only apply margin on desktop when sidebar is expanded
  const shouldApplyMargin = isExpanded && !isMobile && !isTablet;

  return (
    <main
      className={cn(
        "min-h-screen flex justify-center",
        "transition-all duration-300 ease-in-out",
        // max-md:!pt-16 (important, so a page's own pt-* cannot undo it) leaves room for the floating menu button, which
        // otherwise covers the page title.
        "px-4 py-8 md:px-6 md:py-10 lg:px-8 lg:py-12 max-md:!pt-16",
        shouldApplyMargin && "lg:ml-[280px]",
        className
      )}
    >
      <div className="content-wrapper w-full max-w-[1000px]">
        {children}
      </div>
    </main>
  );
}


