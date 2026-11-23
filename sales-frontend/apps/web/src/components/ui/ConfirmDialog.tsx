"use client";

import { Loader2 } from "lucide-react";
import { useState } from "react";

import { cn } from "@/lib/utils";

import { Modal } from "./Modal";

export interface ConfirmDialogProps {
  open: boolean;
  title?: string;
  message?: React.ReactNode;
  confirmLabel?: string;
  cancelLabel?: string;
  variant?: "default" | "danger";
  onConfirm: () => void | Promise<void>;
  onCancel: () => void;
}

export function ConfirmDialog({
  open,
  title = "Are you sure?",
  message,
  confirmLabel = "Confirm",
  cancelLabel = "Cancel",
  variant = "default",
  onConfirm,
  onCancel,
}: ConfirmDialogProps) {
  const [busy, setBusy] = useState(false);

  async function handleConfirm() {
    if (busy) return;
    setBusy(true);
    try {
      await onConfirm();
    } finally {
      setBusy(false);
    }
  }

  return (
    <Modal
      open={open}
      onClose={busy ? () => {} : onCancel}
      title={title}
      size="sm"
      closeOnBackdrop={!busy}
      showClose={false}
      ariaLabel={title}
      footer={
        <>
          <button
            type="button"
            onClick={onCancel}
            disabled={busy}
            className={cn(
              "px-3 py-2 text-xs rounded-md",
              "text-[var(--text-secondary)] hover:bg-[var(--bg-hover)]",
              "disabled:opacity-60"
            )}
          >
            {cancelLabel}
          </button>
          <button
            type="button"
            onClick={handleConfirm}
            disabled={busy}
            className={cn(
              "flex items-center gap-2 px-4 py-2 text-xs font-medium rounded-md",
              "text-white hover:opacity-90 disabled:opacity-60",
              variant === "danger"
                ? "bg-red-500 hover:bg-red-600"
                : "bg-[var(--accent-primary)]"
            )}
          >
            {busy && <Loader2 size={12} className="animate-spin" />}
            {confirmLabel}
          </button>
        </>
      }
    >
      {message && (
        <p className="text-sm text-[var(--text-secondary)] leading-relaxed">
          {message}
        </p>
      )}
    </Modal>
  );
}
