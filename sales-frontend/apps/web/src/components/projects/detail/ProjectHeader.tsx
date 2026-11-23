"use client";

import { Building2, Clock, MessageSquarePlus, Pencil, Trash2 } from "lucide-react";

import { DropdownMenu } from "@/components/ui/DropdownMenu";
import type { Deal } from "@/lib/types";

export interface ProjectHeaderProps {
  deal: Deal;
  isCreatingChat: boolean;
  onNewChat: () => void;
  onRenameProject: () => void;
  onDeleteProject: () => void;
}

// Mirrors services.deal_staleness.STALE_THRESHOLD_DAYS on the backend --
// the point this flag turns on should match when the proactive Slack
// nudge would fire, so the UI and the DM agree on what "quiet" means.
const STALE_THRESHOLD_HOURS = 7 * 24;

function formatLastContact(iso: string | null): { label: string; isStale: boolean } {
  if (!iso) return { label: "No contact yet", isStale: false };
  const contacted = new Date(iso).getTime();
  const hours = (Date.now() - contacted) / 3_600_000;
  const isStale = hours >= STALE_THRESHOLD_HOURS;
  if (hours < 1) return { label: "Last contact: just now", isStale };
  if (hours < 24) return { label: `Last contact: ${Math.round(hours)}h ago`, isStale };
  const days = Math.round(hours / 24);
  return { label: `Last contact: ${days}d ago`, isStale };
}

export function ProjectHeader({
  deal,
  isCreatingChat,
  onNewChat,
  onRenameProject,
  onDeleteProject,
}: ProjectHeaderProps) {
  const lastContact = formatLastContact(deal.last_contacted_at);

  return (
    <header className="flex items-start justify-between mb-6 gap-4 group">
      <div className="min-w-0">
        <div className="flex items-center gap-2 mb-1">
          <h1 className="text-2xl font-semibold text-[var(--text-primary)] truncate">
            {deal.name}
          </h1>
          {deal.external_crm && (
            <span className="text-[10px] px-1.5 py-0.5 rounded bg-[var(--bg-tertiary)] text-[var(--text-secondary)] uppercase tracking-wider">
              {deal.external_crm}
            </span>
          )}
        </div>
        {deal.company_name && (
          <p className="text-sm text-[var(--text-secondary)] flex items-center gap-1.5">
            <Building2 size={13} />
            {deal.company_name}
          </p>
        )}
        <p
          className={
            lastContact.isStale
              ? "text-sm text-amber-600 dark:text-amber-400 flex items-center gap-1.5 mt-1"
              : "text-sm text-[var(--text-tertiary)] flex items-center gap-1.5 mt-1"
          }
        >
          <Clock size={13} />
          {lastContact.label}
          {lastContact.isStale && " — this project has gone quiet"}
        </p>
      </div>

      <div className="flex items-center gap-2">
        <button
          type="button"
          onClick={onNewChat}
          disabled={isCreatingChat}
          className="flex items-center gap-2 px-3 py-2 text-sm font-medium rounded-md bg-[var(--accent-primary)] text-white hover:opacity-90 disabled:opacity-60 whitespace-nowrap"
        >
          <MessageSquarePlus size={14} />
          {isCreatingChat ? "Starting…" : "New chat"}
        </button>
        <DropdownMenu
          buttonLabel="Project options"
          items={[
            {
              label: "Rename project",
              icon: <Pencil size={13} />,
              onSelect: onRenameProject,
            },
            // Only the owner can delete a project (the server enforces it too).
            ...(deal.my_role === "collaborator"
              ? []
              : [
                  {
                    label: "Delete project",
                    icon: <Trash2 size={13} />,
                    variant: "danger" as const,
                    onSelect: onDeleteProject,
                  },
                ]),
          ]}
          triggerClassName="!opacity-100 p-2"
        />
      </div>
    </header>
  );
}
