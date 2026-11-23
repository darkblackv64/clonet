"use client";

import { Loader2 } from "lucide-react";
import { useEffect, useState } from "react";

import { Modal } from "@/components/ui/Modal";
import { cn } from "@/lib/utils";

export interface NewChatDialogProps {
  open: boolean;
  onCancel: () => void;
  onSubmit: (title: string | null) => void | Promise<void>;
  projectName?: string;
}

export function NewChatDialog({
  open,
  onCancel,
  onSubmit,
  projectName,
}: NewChatDialogProps) {
  const [title, setTitle] = useState("");
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    if (open) {
      setTitle("");
      setBusy(false);
    }
  }, [open]);

  async function handleSubmit(event: React.FormEvent) {
    event.preventDefault();
    if (busy) return;
    setBusy(true);
    try {
      const trimmed = title.trim();
      await onSubmit(trimmed ? trimmed : null);
    } finally {
      setBusy(false);
    }
  }

  return (
    <Modal
      open={open}
      onClose={busy ? () => {} : onCancel}
      title="New chat"
      description={
        projectName
          ? `This chat will live inside ${projectName}.`
          : "Give your chat a title (optional)."
      }
      size="sm"
      closeOnBackdrop={!busy}
      ariaLabel="Start a new chat"
    >
      <form onSubmit={handleSubmit} className="space-y-4">
        <div>
          <label className="block text-xs font-medium text-[var(--text-secondary)] mb-1">
            Title <span className="text-[var(--text-tertiary)]">(optional)</span>
          </label>
          <input
            type="text"
            value={title}
            onChange={(event) => setTitle(event.target.value)}
            placeholder="e.g. Discovery call follow-up"
            maxLength={200}
            autoFocus
            className={cn(
              "w-full px-3 py-2 rounded-md border text-sm",
              "border-[var(--border-default)] bg-[var(--bg-secondary)]",
              "text-[var(--text-primary)] placeholder:text-[var(--text-tertiary)]",
              "focus:outline-none focus:ring-2 focus:ring-[var(--accent-primary)]"
            )}
          />
          <p className="mt-1.5 text-[11px] text-[var(--text-tertiary)]">
            Leave empty and we&apos;ll title it from your first message.
          </p>
        </div>

        <div className="flex items-center justify-end gap-2 pt-1">
          <button
            type="button"
            onClick={onCancel}
            disabled={busy}
            className="px-3 py-2 text-xs rounded-md text-[var(--text-secondary)] hover:bg-[var(--bg-hover)] disabled:opacity-60"
          >
            Cancel
          </button>
          <button
            type="submit"
            disabled={busy}
            className="flex items-center gap-2 px-4 py-2 text-xs font-medium rounded-md bg-[var(--accent-primary)] text-white hover:opacity-90 disabled:opacity-60"
          >
            {busy && <Loader2 size={12} className="animate-spin" />}
            Start chat
          </button>
        </div>
      </form>
    </Modal>
  );
}
