"use client";

import type { InputHTMLAttributes } from "react";

import { cn } from "@/lib/utils";

export interface LabeledInputProps
  extends InputHTMLAttributes<HTMLInputElement> {
  label: string;
}

export function LabeledInput({ label, className, ...inputProps }: LabeledInputProps) {
  return (
    <label className="flex flex-col gap-1.5 text-sm font-medium text-[var(--text-primary)]">
      {label}
      <input
        {...inputProps}
        className={cn(
          "rounded-lg border border-[var(--border-input)] bg-[var(--bg-secondary)] px-3 py-2.5",
          "text-[var(--text-primary)] placeholder:text-[var(--text-tertiary)]",
          "outline-none transition",
          "focus:border-[var(--accent-primary)] focus:ring-2 focus:ring-[var(--accent-primary)]/30",
          className
        )}
      />
    </label>
  );
}
