"use client";

import { Pencil, Trash2 } from "lucide-react";
import Link from "next/link";

import { DropdownMenu } from "@/components/ui/DropdownMenu";
import type { SessionResponse } from "@/lib/types";

const TIMESTAMP_FORMAT: Intl.DateTimeFormatOptions = {
  month: "short",
  day: "numeric",
  hour: "2-digit",
  minute: "2-digit",
};

function formatTimestamp(iso: string): string {
  return new Date(iso).toLocaleString(undefined, TIMESTAMP_FORMAT);
}

export interface ProjectChatItemProps {
  session: SessionResponse;
  onRename: (session: SessionResponse) => void;
  onDelete: (session: SessionResponse) => void;
}

export function ProjectChatItem({
  session,
  onRename,
  onDelete,
}: ProjectChatItemProps) {
  const title = session.title ?? "Untitled chat";
  return (
    <li className="group relative flex items-center gap-2 rounded-lg border border-[var(--border-default)] bg-[var(--bg-secondary)] hover:border-[var(--accent-primary)] transition-colors">
      <Link
        href={`/chat/${session.id}`}
        className="block flex-1 p-3 min-w-0"
      >
        <div className="flex items-center justify-between gap-3">
          <span className="text-sm font-medium text-[var(--text-primary)] line-clamp-1">
            {title}
          </span>
          <span className="text-[11px] text-[var(--text-tertiary)] whitespace-nowrap">
            {formatTimestamp(session.updated_at)}
          </span>
        </div>
      </Link>
      <div className="pr-2">
        <DropdownMenu
          buttonLabel={`Chat options for ${title}`}
          items={[
            {
              label: "Rename",
              icon: <Pencil size={13} />,
              onSelect: () => onRename(session),
            },
            {
              label: "Delete",
              icon: <Trash2 size={13} />,
              variant: "danger",
              onSelect: () => onDelete(session),
            },
          ]}
        />
      </div>
    </li>
  );
}
