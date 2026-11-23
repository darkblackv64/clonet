"use client";

import { X } from "lucide-react";
import { useEffect, useRef } from "react";
import { createPortal } from "react-dom";

import { cn } from "@/lib/utils";

export interface DrawerProps {
  open: boolean;
  onClose: () => void;
  title?: React.ReactNode;
  children?: React.ReactNode;
  width?: "sm" | "md" | "lg";
  ariaLabel?: string;
}

const WIDTH_CLASS: Record<NonNullable<DrawerProps["width"]>, string> = {
  sm: "max-w-md",
  md: "max-w-xl",
  lg: "max-w-3xl",
};

/**
 * Right-side slide-over panel. Same interaction conventions as `Modal`
 * (Escape to close, backdrop click to close, body-scroll lock) — use this
 * instead of a route change when the user is quick-viewing/acting on one
 * item from a list without wanting to lose that list's context.
 */
export function Drawer({
  open,
  onClose,
  title,
  children,
  width = "md",
  ariaLabel,
}: DrawerProps) {
  const panelRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!open) return;
    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Escape") onClose();
    };
    document.addEventListener("keydown", onKey);
    const prevOverflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    panelRef.current?.focus();
    return () => {
      document.removeEventListener("keydown", onKey);
      document.body.style.overflow = prevOverflow;
    };
  }, [open, onClose]);

  if (!open) return null;
  if (typeof document === "undefined") return null;

  return createPortal(
    <div className="fixed inset-0 z-[3000] flex justify-end">
      <div
        className="absolute inset-0 bg-black/50"
        onClick={onClose}
        aria-hidden="true"
      />
      <div
        ref={panelRef}
        role="dialog"
        aria-modal="true"
        aria-label={ariaLabel}
        tabIndex={-1}
        className={cn(
          "relative flex h-full w-full flex-col overflow-hidden",
          "border-l border-[var(--border-default)] bg-[var(--bg-primary)] shadow-xl outline-none",
          "animate-in slide-in-from-right duration-200 ease-out",
          WIDTH_CLASS[width]
        )}
      >
        <header className="flex items-center justify-between gap-4 border-b border-[var(--border-default)] px-5 py-4 shrink-0">
          <h2 className="min-w-0 truncate text-base font-semibold text-[var(--text-primary)]">
            {title}
          </h2>
          <button
            type="button"
            onClick={onClose}
            className="shrink-0 rounded-md p-1 text-[var(--text-secondary)] hover:bg-[var(--bg-hover)]"
            aria-label="Close panel"
          >
            <X size={16} />
          </button>
        </header>
        <div className="flex-1 overflow-y-auto p-5">{children}</div>
      </div>
    </div>,
    document.body
  );
}
