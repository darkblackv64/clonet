"use client";

import { Menu, X } from "lucide-react";

import { cn } from "@/lib/utils";

import { useSidebar } from "./SidebarContext";

export function SidebarToggle() {
  const { isExpanded, toggleSidebar } = useSidebar();

  return (
    <button
      id="sidebar-toggle"
      type="button"
      onClick={toggleSidebar}
      className={cn(
        "fixed top-5 z-[2001]",
        "flex items-center justify-center",
        "size-10 rounded-full",
        "bg-[var(--bg-secondary)] border border-[var(--border-default)]",
        "text-[var(--text-primary)]",
        "transition-smooth",
        "hover:bg-[var(--bg-hover)] hover:border-[var(--border-hover)]",
        "focus:outline-none focus-visible:ring-2 focus-visible:ring-[var(--accent-primary)]",
        // When sidebar is expanded, position button just outside the sidebar (right edge)
        // When collapsed, position button on left side
        isExpanded ? "left-[260px]" : "left-5"
      )}
      aria-label={isExpanded ? "Close navigation sidebar" : "Open navigation sidebar"}
      aria-expanded={isExpanded}
    >
      {isExpanded ? (
        <X className="size-5" aria-hidden="true" />
      ) : (
        <Menu className="size-5" aria-hidden="true" />
      )}
    </button>
  );
}

