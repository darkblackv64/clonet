"use client";

import { Brain } from "lucide-react";

import { cn } from "@/lib/utils";

export type MemoryStatus =
  | { state: "idle" }
  | { state: "building"; company?: string; sources?: string[] }
  | { state: "ready"; sources?: string[] };

export interface MemoryBannerProps {
  status: MemoryStatus;
}

export function MemoryBanner({ status }: MemoryBannerProps) {
  if (status.state === "idle") {
    return null;
  }

  const isBuilding = status.state === "building";

  return (
    <div
      role="status"
      className={cn(
        "mx-4 mt-3 flex items-center gap-2 rounded-lg px-3 py-2 text-xs text-[var(--text-primary)]",
        isBuilding
          ? "border border-[var(--accent-primary)]/30 bg-[var(--accent-primary)]/10"
          : "border border-emerald-500/30 bg-emerald-500/10"
      )}
    >
      <Brain
        size={14}
        className={
          isBuilding
            ? "text-[var(--accent-primary)] animate-pulse"
            : "text-emerald-500"
        }
      />
      {isBuilding ? <BuildingLabel status={status} /> : <ReadyLabel status={status} />}
    </div>
  );
}

interface BuildingLabelProps {
  status: Extract<MemoryStatus, { state: "building" }>;
}

function BuildingLabel({ status }: BuildingLabelProps) {
  const companySuffix = status.company ? ` for ${status.company}` : "";
  const sourcesSuffix =
    status.sources && status.sources.length > 0
      ? ` from ${status.sources.join(", ")}`
      : "";
  return (
    <span>
      Building project memory{companySuffix}{sourcesSuffix}…
    </span>
  );
}

interface ReadyLabelProps {
  status: Extract<MemoryStatus, { state: "ready" }>;
}

function ReadyLabel({ status }: ReadyLabelProps) {
  const suffix =
    status.sources && status.sources.length > 0
      ? ` (${status.sources.join(", ")})`
      : "";
  return <span>Memory ready{suffix}</span>;
}
