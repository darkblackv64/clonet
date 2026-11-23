"use client";

import { ConfirmDialog } from "@/components/ui/ConfirmDialog";

export type SidebarItemKind = "chat" | "deal";

export interface DeleteSidebarItemTarget {
  kind: SidebarItemKind;
  id: string;
  label: string;
}

export interface DeleteSidebarItemDialogProps {
  target: DeleteSidebarItemTarget | null;
  onConfirm: () => void | Promise<void>;
  onCancel: () => void;
}

export function DeleteSidebarItemDialog({
  target,
  onConfirm,
  onCancel,
}: DeleteSidebarItemDialogProps) {
  return (
    <ConfirmDialog
      open={target !== null}
      variant="danger"
      title={target?.kind === "deal" ? "Delete project?" : "Delete chat?"}
      message={target ? <DialogMessage target={target} /> : null}
      confirmLabel="Delete"
      onConfirm={onConfirm}
      onCancel={onCancel}
    />
  );
}

interface DialogMessageProps {
  target: DeleteSidebarItemTarget;
}

function DialogMessage({ target }: DialogMessageProps) {
  const highlighted = (
    <span className="font-medium text-[var(--text-primary)]">
      {target.label}
    </span>
  );

  if (target.kind === "deal") {
    return (
      <>
        {highlighted} and all of its chats and memory will be permanently
        removed. This can&apos;t be undone.
      </>
    );
  }

  return (
    <>
      {highlighted} will be permanently removed. This can&apos;t be undone.
    </>
  );
}
