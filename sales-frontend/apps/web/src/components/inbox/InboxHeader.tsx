"use client";

import { Inbox as InboxIcon } from "lucide-react";

export interface InboxHeaderProps {
  pendingCount: number;
  showPendingBadge: boolean;
}

export function InboxHeader({
  pendingCount,
  showPendingBadge,
}: InboxHeaderProps) {
  return (
    <header className="mb-6">
      <div className="flex items-center gap-2 mb-1">
        <InboxIcon size={20} className="text-[var(--text-secondary)]" />
        <h1 className="text-2xl font-semibold text-[var(--text-primary)]">
          Inbox
        </h1>
        {showPendingBadge && pendingCount > 0 && (
          <span className="ml-2 px-2 py-0.5 rounded-full text-[11px] font-semibold bg-[var(--accent-primary)]/15 text-[var(--accent-primary)]">
            {pendingCount}
          </span>
        )}
      </div>
      <p className="text-sm text-[var(--text-secondary)]">
        Every CRM write the agent proposed, across chats. Approve or cancel
        from here or from the original conversation.
      </p>
    </header>
  );
}
