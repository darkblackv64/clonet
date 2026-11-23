"use client";

import { cn } from "@/lib/utils";

export type StatusTone = "active" | "ready";

export interface StatusDotProps {
  label: string;
  tone: StatusTone;
}

export function StatusDot({ label, tone }: StatusDotProps) {
  const isActive = tone === "active";
  return (
    <span
      className={cn(
        "text-xs",
        isActive
          ? "text-[var(--accent-primary)]"
          : "text-[var(--text-tertiary)]"
      )}
    >
      <span className="inline-flex items-center gap-1.5">
        <span
          className={cn(
            "w-1.5 h-1.5 rounded-full",
            isActive
              ? "bg-[var(--accent-primary)] animate-pulse"
              : "bg-emerald-500"
          )}
        />
        {label}
      </span>
    </span>
  );
}
