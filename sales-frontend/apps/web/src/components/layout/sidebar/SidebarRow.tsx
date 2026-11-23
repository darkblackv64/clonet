"use client";

import Link from "next/link";
import type { ReactNode } from "react";

import { cn } from "@/lib/utils";

export interface SidebarRowProps {
  href: string;
  label: string;
  icon?: ReactNode;
  meta?: string;
  badge?: number;
  isActive?: boolean;
  actions?: ReactNode;
}

export function SidebarRow({
  href,
  label,
  icon,
  meta,
  badge,
  isActive,
  actions,
}: SidebarRowProps) {
  return (
    <div
      className={cn(
        "group relative flex items-center gap-2 px-3 py-1.5 mx-2 rounded-md transition-colors",
        "text-[13px] text-[var(--text-secondary)]",
        "hover:bg-[var(--bg-hover)] hover:text-[var(--text-primary)]",
        isActive && "bg-[var(--accent-primary)]/10 text-[var(--text-primary)] font-medium"
      )}
    >
      {isActive && (
        <span className="absolute left-0 top-1.5 bottom-1.5 w-[3px] rounded-full bg-[var(--accent-primary)]" />
      )}
      <Link href={href} className="flex items-center gap-2 flex-1 min-w-0">
        {icon && (
          <span
            className={cn(
              "flex-shrink-0 transition-colors",
              isActive
                ? "text-[var(--accent-primary)]"
                : "text-[var(--text-tertiary)] group-hover:text-[var(--text-secondary)]"
            )}
          >
            {icon}
          </span>
        )}
        <span className="truncate flex-1">{label}</span>
        {meta && (
          <span className="text-[11px] text-[var(--text-tertiary)] whitespace-nowrap">
            {meta}
          </span>
        )}
        {typeof badge === "number" && badge > 0 && (
          <span className="ml-1 px-1.5 py-0.5 rounded-full text-[10px] font-semibold bg-[var(--accent-primary)]/15 text-[var(--accent-primary)]">
            {badge > 9 ? "9+" : badge}
          </span>
        )}
      </Link>
      {actions}
    </div>
  );
}
