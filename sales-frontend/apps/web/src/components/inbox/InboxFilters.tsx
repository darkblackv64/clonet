"use client";

import { cn } from "@/lib/utils";
import type { CrmAuditStatus } from "@/lib/types";

export type InboxFilterId = CrmAuditStatus | "all";

export interface InboxFilterOption {
  id: InboxFilterId;
  label: string;
}

export interface InboxFiltersProps {
  options: readonly InboxFilterOption[];
  value: InboxFilterId;
  onChange: (next: InboxFilterId) => void;
}

export function InboxFilters({
  options,
  value,
  onChange,
}: InboxFiltersProps) {
  return (
    <div className="flex gap-2 mb-5">
      {options.map((option) => (
        <FilterPill
          key={option.id}
          label={option.label}
          isActive={option.id === value}
          onClick={() => onChange(option.id)}
        />
      ))}
    </div>
  );
}

interface FilterPillProps {
  label: string;
  isActive: boolean;
  onClick: () => void;
}

function FilterPill({ label, isActive, onClick }: FilterPillProps) {
  return (
    <button
      type="button"
      onClick={onClick}
      className={cn(
        "px-3 py-1.5 rounded-full text-xs transition-colors",
        isActive
          ? "font-medium bg-[var(--accent-primary)]/15 text-[var(--accent-primary)] border border-[var(--accent-primary)]/30"
          : "text-[var(--text-secondary)] border border-[var(--border-default)] hover:bg-[var(--bg-hover)]"
      )}
    >
      {label}
    </button>
  );
}
