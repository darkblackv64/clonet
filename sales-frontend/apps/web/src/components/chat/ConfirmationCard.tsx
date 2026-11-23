"use client";

import { useState } from "react";
import {
  AlertTriangle,
  Check,
  CheckCircle2,
  Loader2,
  Pencil,
  X,
  XCircle,
} from "lucide-react";
import { cn } from "@/lib/utils";
import apiClient from "@/lib/api-client";
import { Button } from "@/components/ui/button";
import { useSidebar } from "@/components/layout";
import type { CrmConfirmation } from "@/lib/types";

interface ConfirmationCardProps {
  confirmation: CrmConfirmation;
  onUpdated?: (updated: CrmConfirmation) => void;
  className?: string;
}

// Mirrors services.crm_proposals.EDITABLE_PAYLOAD_FIELDS on the backend --
// deliberately narrow (e.g. an email's `to` address is never editable
// here; changing a recipient is a new proposal, not a quick edit).
const EDITABLE_FIELDS: Record<string, string[]> = {
  "gmail:send_email": ["subject", "body"],
  "gmail:create_draft": ["subject", "body"],
};

function getEditableFields(provider: string, action: string): string[] {
  return EDITABLE_FIELDS[`${provider}:${action}`] ?? [];
}

const STATUS_BADGE: Record<
  CrmConfirmation["status"],
  { label: string; className: string; icon: typeof Check } | null
> = {
  pending: null,
  confirmed: null,
  executed: {
    label: "Done",
    className: "bg-emerald-500/15 text-emerald-400 border-emerald-500/30",
    icon: CheckCircle2,
  },
  failed: {
    label: "Failed",
    className: "bg-red-500/15 text-red-400 border-red-500/30",
    icon: XCircle,
  },
  cancelled: {
    label: "Cancelled",
    className: "bg-slate-500/15 text-slate-400 border-slate-500/30",
    icon: X,
  },
};

function formatProvider(provider: string): string {
  return provider.charAt(0).toUpperCase() + provider.slice(1);
}

function extractErrorMessage(result: CrmConfirmation["result"]): string | null {
  if (!result || typeof result !== "object") return null;
  const err = (result as Record<string, unknown>).error;
  return typeof err === "string" ? err : null;
}

export function ConfirmationCard({
  confirmation,
  onUpdated,
  className,
}: ConfirmationCardProps) {
  const [busy, setBusy] = useState<"confirm" | "cancel" | "edit" | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [isEditing, setIsEditing] = useState(false);
  const [draftValues, setDraftValues] = useState<Record<string, string>>({});
  const { refreshSidebarData } = useSidebar();

  const isPending = confirmation.status === "pending";
  const badge = STATUS_BADGE[confirmation.status];
  const executedError =
    confirmation.status === "failed"
      ? extractErrorMessage(confirmation.result)
      : null;
  const editableFields = getEditableFields(confirmation.provider, confirmation.action);

  async function handleActionError(err: unknown) {
    setError((err as Error).message);
    // The most likely cause of a failed confirm/cancel is that this
    // proposal was already resolved elsewhere (another tab, a concurrent
    // click that won the race server-side) -- re-sync this card with
    // reality instead of leaving stale "Confirm/Cancel" buttons on an
    // already-executed/cancelled proposal. A failed refetch (e.g. the
    // proposal was deleted) just leaves the error message showing.
    try {
      const current = await apiClient.crmConfirmations.get(confirmation.id);
      onUpdated?.(current);
      if (current.status !== "pending") {
        // The status badge now tells the real story -- a leftover "already
        // confirmed" error under it would just be confusing noise.
        setError(null);
      }
    } catch {
      // Keep the original error visible; nothing more to do here.
    }
  }

  async function handleConfirm() {
    if (busy) return;
    setBusy("confirm");
    setError(null);
    try {
      const updated = await apiClient.crmConfirmations.confirm(confirmation.id);
      onUpdated?.(updated);
      refreshSidebarData();
    } catch (err) {
      await handleActionError(err);
    } finally {
      setBusy(null);
    }
  }

  async function handleCancel() {
    if (busy) return;
    setBusy("cancel");
    setError(null);
    try {
      const updated = await apiClient.crmConfirmations.cancel(confirmation.id);
      onUpdated?.(updated);
      refreshSidebarData();
    } catch (err) {
      await handleActionError(err);
    } finally {
      setBusy(null);
    }
  }

  function openEdit() {
    const initial: Record<string, string> = {};
    for (const field of editableFields) {
      const value = confirmation.payload[field];
      initial[field] = typeof value === "string" ? value : "";
    }
    setDraftValues(initial);
    setError(null);
    setIsEditing(true);
  }

  async function handleSaveEdit() {
    if (busy) return;
    setBusy("edit");
    setError(null);
    try {
      const updated = await apiClient.crmConfirmations.edit(confirmation.id, draftValues);
      onUpdated?.(updated);
      setIsEditing(false);
    } catch (err) {
      await handleActionError(err);
    } finally {
      setBusy(null);
    }
  }

  return (
    <div
      role="group"
      aria-label={`Confirm ${confirmation.provider} action`}
      className={cn(
        "rounded-xl border border-[var(--border-default)]",
        "bg-[var(--bg-secondary)] p-4 shadow-sm",
        className
      )}
    >
      <div className="flex items-start justify-between gap-3">
        <div className="flex min-w-0 items-start gap-2">
          <AlertTriangle
            size={18}
            className="mt-0.5 shrink-0 text-amber-400"
          />
          <div className="min-w-0">
            <div className="flex items-center gap-2 text-xs uppercase tracking-wide text-[var(--text-tertiary)]">
              <span>{formatProvider(confirmation.provider)}</span>
              <span aria-hidden>·</span>
              <span>{confirmation.action.replace(/_/g, " ")}</span>
            </div>
            <p className="mt-1 break-words text-sm font-medium text-[var(--text-primary)]">
              {confirmation.summary}
            </p>
          </div>
        </div>
        {badge ? (
          <span
            className={cn(
              "flex shrink-0 items-center gap-1 rounded-full border px-2 py-0.5 text-[11px] font-medium",
              badge.className
            )}
          >
            <badge.icon size={12} />
            {badge.label}
          </span>
        ) : null}
      </div>

      {confirmation.provider === "clonett" &&
      confirmation.action === "share_context" &&
      Array.isArray(confirmation.payload.items) ? (
        <ul className="mt-3 max-h-56 space-y-2 overflow-y-auto rounded-md border border-[var(--border-default)] p-3 text-xs text-[var(--text-secondary)]">
          {(confirmation.payload.items as Record<string, unknown>[]).map((item, i) => (
            <li key={i}>
              <span className="text-[var(--text-tertiary)]">
                {String(item.occurred_at ?? "").slice(0, 10)}
                {item.counterpart ? ` · ${String(item.counterpart)}` : ""}
              </span>
              <br />
              <span className="text-[var(--text-primary)]">{String(item.summary ?? "")}</span>
            </li>
          ))}
        </ul>
      ) : null}

      {executedError ? (
        <p className="mt-3 rounded-md border border-red-500/20 bg-red-500/5 px-3 py-2 text-xs text-red-300">
          ❌ {executedError}
        </p>
      ) : null}

      {isPending && (confirmation.warnings?.length ?? 0) > 0 ? (
        <ul className="mt-3 space-y-1 rounded-md border border-amber-500/30 bg-amber-500/5 px-3 py-2 text-xs text-amber-200">
          {confirmation.warnings?.map((note) => (
            <li key={note}>
              {note.startsWith("Fix before sending") ? "⚠️ " : "💡 "}
              {note}
            </li>
          ))}
        </ul>
      ) : null}

      {error ? (
        <p className="mt-3 rounded-md border border-red-500/20 bg-red-500/5 px-3 py-2 text-xs text-red-300">
          {error}
        </p>
      ) : null}

      {isPending && isEditing ? (
        <div className="mt-3 space-y-2">
          {editableFields.map((field) => (
            <div key={field}>
              <label className="mb-1 block text-xs font-medium capitalize text-[var(--text-tertiary)]">
                {field}
              </label>
              {field === "body" ? (
                <textarea
                  value={draftValues[field] ?? ""}
                  onChange={(e) =>
                    setDraftValues((prev) => ({ ...prev, [field]: e.target.value }))
                  }
                  rows={5}
                  className="w-full resize-y rounded-md border border-[var(--border-default)] bg-[var(--bg-primary)] px-2.5 py-1.5 text-sm text-[var(--text-primary)] focus:outline-none focus:ring-1 focus:ring-[var(--accent-primary)]"
                />
              ) : (
                <input
                  type="text"
                  value={draftValues[field] ?? ""}
                  onChange={(e) =>
                    setDraftValues((prev) => ({ ...prev, [field]: e.target.value }))
                  }
                  className="w-full rounded-md border border-[var(--border-default)] bg-[var(--bg-primary)] px-2.5 py-1.5 text-sm text-[var(--text-primary)] focus:outline-none focus:ring-1 focus:ring-[var(--accent-primary)]"
                />
              )}
            </div>
          ))}
          <div className="flex items-center justify-end gap-2 pt-1">
            <Button
              variant="outline"
              size="sm"
              onClick={() => setIsEditing(false)}
              disabled={busy !== null}
            >
              Cancel edit
            </Button>
            <Button size="sm" onClick={handleSaveEdit} disabled={busy !== null}>
              {busy === "edit" ? (
                <Loader2 size={14} className="animate-spin" />
              ) : (
                <Check size={14} />
              )}
              Save
            </Button>
          </div>
        </div>
      ) : null}

      {isPending && !isEditing ? (
        <div className="mt-4 flex items-center justify-end gap-2">
          {editableFields.length > 0 ? (
            <Button
              variant="outline"
              size="sm"
              onClick={openEdit}
              disabled={busy !== null}
              className="mr-auto"
            >
              <Pencil size={14} />
              Edit
            </Button>
          ) : null}
          <Button variant="outline" size="sm" onClick={handleCancel} disabled={busy !== null}>
            {busy === "cancel" ? (
              <Loader2 size={14} className="animate-spin" />
            ) : (
              <X size={14} />
            )}
            Cancel
          </Button>
          <Button size="sm" onClick={handleConfirm} disabled={busy !== null}>
            {busy === "confirm" ? (
              <Loader2 size={14} className="animate-spin" />
            ) : (
              <Check size={14} />
            )}
            Confirm
          </Button>
        </div>
      ) : null}
    </div>
  );
}
