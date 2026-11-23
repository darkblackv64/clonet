"use client";

import { X } from "lucide-react";
import { useEffect, useRef } from "react";
import { createPortal } from "react-dom";

import { cn } from "@/lib/utils";

export interface ModalProps {
  open: boolean;
  onClose: () => void;
  title?: React.ReactNode;
  description?: React.ReactNode;
  children?: React.ReactNode;
  footer?: React.ReactNode;
  size?: "sm" | "md" | "lg";
  closeOnBackdrop?: boolean;
  showClose?: boolean;
  ariaLabel?: string;
}

const SIZE_CLASS: Record<NonNullable<ModalProps["size"]>, string> = {
  sm: "max-w-sm",
  md: "max-w-lg",
  lg: "max-w-2xl",
};

export function Modal({
  open,
  onClose,
  title,
  description,
  children,
  footer,
  size = "md",
  closeOnBackdrop = true,
  showClose = true,
  ariaLabel,
}: ModalProps) {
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
    <div className="fixed inset-0 z-[3000] flex items-center justify-center p-4">
      <div
        className="absolute inset-0 bg-black/50"
        onClick={closeOnBackdrop ? onClose : undefined}
        aria-hidden="true"
      />
      <div
        ref={panelRef}
        role="dialog"
        aria-modal="true"
        aria-label={ariaLabel}
        tabIndex={-1}
        className={cn(
          "relative w-full rounded-2xl border shadow-xl outline-none",
          "border-[var(--border-default)] bg-[var(--bg-primary)]",
          SIZE_CLASS[size]
        )}
      >
        {(title || showClose) && (
          <header className="flex items-start justify-between px-5 py-4 border-b border-[var(--border-default)] gap-4">
            <div className="min-w-0">
              {title && (
                <h2 className="text-base font-semibold text-[var(--text-primary)] truncate">
                  {title}
                </h2>
              )}
              {description && (
                <p className="mt-1 text-xs text-[var(--text-secondary)]">
                  {description}
                </p>
              )}
            </div>
            {showClose && (
              <button
                type="button"
                onClick={onClose}
                className="p-1 rounded-md hover:bg-[var(--bg-hover)] text-[var(--text-secondary)]"
                aria-label="Close dialog"
              >
                <X size={16} />
              </button>
            )}
          </header>
        )}

        {children && <div className="p-5">{children}</div>}

        {footer && (
          <footer className="flex items-center justify-end gap-2 px-5 py-4 border-t border-[var(--border-default)]">
            {footer}
          </footer>
        )}
      </div>
    </div>,
    document.body
  );
}
