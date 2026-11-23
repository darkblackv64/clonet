"use client";

import { Loader2 } from "lucide-react";
import { useEffect, useState } from "react";

import { cn } from "@/lib/utils";

import { Modal } from "./Modal";

export interface PromptDialogProps {
  open: boolean;
  title?: string;
  description?: React.ReactNode;
  label?: string;
  placeholder?: string;
  initialValue?: string;
  confirmLabel?: string;
  cancelLabel?: string;
  optional?: boolean;
  maxLength?: number;
  onSubmit: (value: string) => void | Promise<void>;
  onCancel: () => void;
}

export function PromptDialog({
  open,
  title = "Enter a value",
  description,
  label,
  placeholder,
  initialValue = "",
  confirmLabel = "Save",
  cancelLabel = "Cancel",
  optional = false,
  maxLength = 200,
  onSubmit,
  onCancel,
}: PromptDialogProps) {
  const [value, setValue] = useState(initialValue);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (open) {
      setValue(initialValue);
      setBusy(false);
      setError(null);
    }
  }, [open, initialValue]);

  async function handleSubmit(event: React.FormEvent) {
    event.preventDefault();
    if (busy) return;
    const trimmed = value.trim();
    if (!trimmed && !optional) {
      setError("This field is required");
      return;
    }
    setBusy(true);
    setError(null);
    try {
      await onSubmit(trimmed);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Something went wrong");
    } finally {
      setBusy(false);
    }
  }

  return (
    <Modal
      open={open}
      onClose={busy ? () => {} : onCancel}
      title={title}
      description={description}
      size="sm"
      closeOnBackdrop={!busy}
      ariaLabel={title}
    >
      <form onSubmit={handleSubmit} className="space-y-4">
        <div>
          {label && (
            <label className="block text-xs font-medium text-[var(--text-secondary)] mb-1">
              {label}
            </label>
          )}
          <input
            type="text"
            value={value}
            onChange={(event) => setValue(event.target.value)}
            placeholder={placeholder}
            maxLength={maxLength}
            autoFocus
            className={cn(
              "w-full px-3 py-2 rounded-md border text-sm",
              "border-[var(--border-default)] bg-[var(--bg-secondary)]",
              "text-[var(--text-primary)] placeholder:text-[var(--text-tertiary)]",
              "focus:outline-none focus:ring-2 focus:ring-[var(--accent-primary)]"
            )}
          />
        </div>

        {error && (
          <p className="text-xs text-red-400">{error}</p>
        )}

        <div className="flex items-center justify-end gap-2 pt-1">
          <button
            type="button"
            onClick={onCancel}
            disabled={busy}
            className="px-3 py-2 text-xs rounded-md text-[var(--text-secondary)] hover:bg-[var(--bg-hover)] disabled:opacity-60"
          >
            {cancelLabel}
          </button>
          <button
            type="submit"
            disabled={busy}
            className="flex items-center gap-2 px-4 py-2 text-xs font-medium rounded-md bg-[var(--accent-primary)] text-white hover:opacity-90 disabled:opacity-60"
          >
            {busy && <Loader2 size={12} className="animate-spin" />}
            {confirmLabel}
          </button>
        </div>
      </form>
    </Modal>
  );
}
