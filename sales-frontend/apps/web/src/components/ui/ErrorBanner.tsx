import { AlertTriangle } from "lucide-react";

import { cn } from "@/lib/utils";

export interface ErrorBannerProps {
  message: string;
  className?: string;
}

/**
 * The single shared "something failed" banner. Uses this app's own
 * `--error`/`--text-*` theme tokens rather than raw Tailwind red, so it
 * looks the same everywhere instead of each page having picked its own
 * ad-hoc red (three different implementations existed before this).
 */
export function ErrorBanner({ message, className }: ErrorBannerProps) {
  return (
    <div
      role="alert"
      className={cn(
        "flex items-start gap-2 rounded-md border px-3 py-2.5 text-sm",
        "border-[var(--error)]/30 bg-[var(--error)]/10 text-[var(--error)]",
        className
      )}
    >
      <AlertTriangle size={14} className="mt-0.5 shrink-0" />
      <span>{message}</span>
    </div>
  );
}
