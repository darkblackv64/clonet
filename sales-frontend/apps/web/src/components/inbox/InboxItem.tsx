"use client";

import Link from "next/link";

import { ConfirmationCard } from "@/components/chat";
import type { CrmConfirmation } from "@/lib/types";

const TIMESTAMP_FORMAT: Intl.DateTimeFormatOptions = {
  month: "short",
  day: "numeric",
  hour: "2-digit",
  minute: "2-digit",
};

function formatTimestamp(iso: string): string {
  return new Date(iso).toLocaleString(undefined, TIMESTAMP_FORMAT);
}

export interface InboxItemProps {
  confirmation: CrmConfirmation;
  onUpdated: (next: CrmConfirmation) => void;
}

export function InboxItem({ confirmation, onUpdated }: InboxItemProps) {
  return (
    <li className="space-y-1">
      <div className="flex items-center justify-between px-1 text-[11px] text-[var(--text-tertiary)]">
        <span>{formatTimestamp(confirmation.created_at)}</span>
        {confirmation.session_id && (
          <Link
            href={`/chat/${confirmation.session_id}`}
            className="hover:text-[var(--text-secondary)] underline-offset-2 hover:underline"
          >
            Open chat
          </Link>
        )}
      </div>
      <ConfirmationCard confirmation={confirmation} onUpdated={onUpdated} />
    </li>
  );
}
