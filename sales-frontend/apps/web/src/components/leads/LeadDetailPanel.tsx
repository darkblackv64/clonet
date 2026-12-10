"use client";

import {
  ArrowLeft,
  Ban,
  Briefcase,
  Loader2,
  RefreshCw,
  Sparkles,
  Trash2,
} from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useState } from "react";

import { ConfirmationCard } from "@/components/chat";
import { useSidebar } from "@/components/layout";
import { Button } from "@/components/ui/button";
import { ConfirmDialog } from "@/components/ui/ConfirmDialog";
import { ErrorBanner } from "@/components/ui/ErrorBanner";
import { SkeletonText } from "@/components/ui/skeleton";
import { apiClient } from "@/lib/api-client";
import type { CrmConfirmation, LeadMessage, LeadWithMessages } from "@/lib/types";

import { LeadStatusBadge } from "./LeadStatusBadge";

function formatTimestamp(iso: string): string {
  return new Date(iso).toLocaleString(undefined, {
    month: "short",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });
}

export interface LeadDetailPanelProps {
  leadId: string;
  /** Present when rendered inside a `Drawer` — hides the "Back to backlog"
   * link (the drawer's own close button covers that) and lets the parent
   * know when an action should close the panel (e.g. after conversion). */
  onClose?: () => void;
}

export function LeadDetailPanel({ leadId, onClose }: LeadDetailPanelProps) {
  const router = useRouter();
  const { refreshSidebarData } = useSidebar();

  const [lead, setLead] = useState<LeadWithMessages | null>(null);
  const [confirmations, setConfirmations] = useState<CrmConfirmation[]>([]);
  const [isLoading, setIsLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [isEnriching, setIsEnriching] = useState(false);
  const [isDrafting, setIsDrafting] = useState<"initial" | "followup" | null>(null);
  const [isConverting, setIsConverting] = useState(false);
  const [isCheckingReplies, setIsCheckingReplies] = useState(false);
  const [confirmDelete, setConfirmDelete] = useState(false);

  const load = useCallback(async () => {
    setError(null);
    try {
      const [leadData, confirmationRows] = await Promise.all([
        apiClient.leads.get(leadId),
        apiClient.crmConfirmations.list({ limit: 200 }).catch(() => []),
      ]);
      setLead(leadData);
      setConfirmations(confirmationRows.filter((c) => c.lead_id === leadId));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load lead");
    } finally {
      setIsLoading(false);
    }
  }, [leadId]);

  useEffect(() => {
    setIsLoading(true);
    void load();
  }, [load]);

  async function handleEnrich() {
    setIsEnriching(true);
    setError(null);
    try {
      await apiClient.leads.enrich(leadId);
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Enrichment failed");
    } finally {
      setIsEnriching(false);
    }
  }

  async function handleDraft(kind: "initial" | "followup") {
    setIsDrafting(kind);
    setError(null);
    try {
      await apiClient.leads.draft(leadId, kind);
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Draft generation failed");
    } finally {
      setIsDrafting(null);
    }
  }

  async function handleDoNotContact() {
    setError(null);
    try {
      await apiClient.leads.doNotContact(leadId);
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to update lead");
    }
  }

  async function handleCheckReplies() {
    setIsCheckingReplies(true);
    setError(null);
    try {
      await apiClient.leads.checkReplies(leadId);
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to check for replies");
    } finally {
      setIsCheckingReplies(false);
    }
  }

  async function handleDelete() {
    setError(null);
    try {
      await apiClient.leads.delete(leadId);
      setConfirmDelete(false);
      // In the backlog drawer, closing also reloads the list.
      if (onClose) onClose();
      else router.push("/backlog");
    } catch (err) {
      setConfirmDelete(false);
      setError(err instanceof Error ? err.message : "Failed to delete lead");
    }
  }

  async function handleConvertToDeal() {
    setIsConverting(true);
    setError(null);
    try {
      const deal = await apiClient.leads.convertToDeal(leadId);
      refreshSidebarData();
      onClose?.();
      router.push(`/projects/${deal.id}`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to convert lead to a deal");
      setIsConverting(false);
    }
  }

  if (isLoading) {
    return (
      <div className="space-y-4">
        <SkeletonText lines={2} />
        <SkeletonText lines={4} />
      </div>
    );
  }

  if (!lead) {
    return <ErrorBanner message={error || "Lead not found"} />;
  }

  const canDraft =
    lead.status !== "invalid_email" &&
    lead.status !== "do_not_contact" &&
    lead.status !== "awaiting_decision";
  const canConvert =
    lead.status !== "invalid_email" &&
    lead.status !== "do_not_contact" &&
    lead.status !== "converted";
  const hasSentInitial = lead.messages.some(
    (m) => m.direction === "outbound" && m.kind === "initial" && m.status === "sent"
  );
  const hasOpenDraft = lead.messages.some(
    (m) => m.direction === "outbound" && m.status === "pending_approval"
  );
  // Confirmations tied to this lead but not to any message in its thread —
  // e.g. the calendar.create_event proposal that comes alongside (not
  // instead of) a meeting-confirmation email once a lead proposes a time.
  // Without this section that proposal was invisible anywhere in the UI.
  const messageAuditIds = new Set(lead.messages.map((m) => m.crm_audit_id).filter(Boolean));
  const pendingActions = confirmations.filter(
    (c) => c.status === "pending" && !messageAuditIds.has(c.id)
  );

  return (
    <div>
      {!onClose && (
        <Link
          href="/backlog"
          className="inline-flex items-center gap-1.5 text-xs text-[var(--text-tertiary)] hover:text-[var(--text-primary)] mb-4"
        >
          <ArrowLeft size={12} />
          Back to backlog
        </Link>
      )}

      <div className="flex flex-wrap items-start justify-between gap-4 mb-6">
        <div>
          <h1 className="text-2xl font-semibold text-[var(--text-primary)]">
            {lead.name}
          </h1>
          <p className="text-sm text-[var(--text-tertiary)] mt-1">
            {lead.email}
            {lead.company_name && <> · {lead.company_name}</>}
            {lead.phone && <> · {lead.phone}</>}
          </p>
        </div>
        <div className="flex items-center gap-2">
          <LeadStatusBadge status={lead.status} />
          {lead.status === "converted" && lead.deal_id ? (
            <Button variant="outline" size="sm" asChild>
              <Link href={`/projects/${lead.deal_id}`}>
                <Briefcase size={12} />
                Open deal
              </Link>
            </Button>
          ) : canConvert ? (
            <Button size="sm" onClick={handleConvertToDeal} disabled={isConverting}>
              {isConverting ? (
                <Loader2 size={12} className="animate-spin" />
              ) : (
                <Briefcase size={12} />
              )}
              Convert to deal
            </Button>
          ) : null}
          {lead.status !== "do_not_contact" && lead.status !== "converted" && (
            <Button variant="outline" size="sm" onClick={handleDoNotContact}>
              <Ban size={12} />
              Do not contact
            </Button>
          )}
          {/* Do-not-contact leads stay: they are what stops a re-import from
              contacting the person again (the API refuses too). */}
          {lead.status !== "do_not_contact" && (
            <Button
              variant="outline"
              size="sm"
              onClick={() => setConfirmDelete(true)}
              aria-label="Delete lead"
            >
              <Trash2 size={12} />
              Delete
            </Button>
          )}
        </div>
      </div>

      {error && <ErrorBanner message={error} className="mb-4" />}

      <ConfirmDialog
        open={confirmDelete}
        title="Delete this lead?"
        message="Its drafts and message history are deleted too. A deal created from it stays. To stop contacting someone instead, use Do not contact."
        confirmLabel="Delete lead"
        variant="danger"
        onConfirm={handleDelete}
        onCancel={() => setConfirmDelete(false)}
      />

      <section className="mb-6 rounded-xl border border-[var(--border-default)] bg-[var(--bg-secondary)] p-4">
        <div className="flex items-center justify-between mb-2">
          <h2 className="text-xs font-semibold uppercase tracking-wider text-[var(--text-tertiary)]">
            Research
          </h2>
          <Button variant="outline" size="xs" onClick={handleEnrich} disabled={isEnriching}>
            {isEnriching ? (
              <Loader2 size={12} className="animate-spin" />
            ) : (
              <Sparkles size={12} />
            )}
            {lead.research ? "Refresh research" : "Run research"}
          </Button>
        </div>
        {isEnriching ? (
          <SkeletonText lines={3} />
        ) : lead.research?.summary ? (
          <p className="text-sm text-[var(--text-secondary)] whitespace-pre-wrap">
            {lead.research.summary}
          </p>
        ) : lead.research?.error ? (
          <p className="text-sm text-[var(--text-tertiary)]">
            No research available ({lead.research.error}).
          </p>
        ) : (
          <p className="text-sm text-[var(--text-tertiary)]">
            No research yet — run it before drafting for a less generic email.
          </p>
        )}
      </section>

      {pendingActions.length > 0 && (
        <section className="mb-6">
          <h2 className="text-xs font-semibold uppercase tracking-wider text-[var(--text-tertiary)] mb-3">
            Pending actions
          </h2>
          <ul className="space-y-3">
            {pendingActions.map((confirmation) => (
              <li key={confirmation.id}>
                <ConfirmationCard
                  confirmation={confirmation}
                  onUpdated={(updated) =>
                    setConfirmations((prev) =>
                      prev.map((c) => (c.id === updated.id ? updated : c))
                    )
                  }
                />
              </li>
            ))}
          </ul>
        </section>
      )}

      <section className="mb-6">
        <div className="flex items-center justify-between mb-3">
          <h2 className="text-xs font-semibold uppercase tracking-wider text-[var(--text-tertiary)]">
            Thread
          </h2>
          <div className="flex items-center gap-2">
          {lead.gmail_thread_id && (
            <Button
              variant="outline"
              size="xs"
              onClick={handleCheckReplies}
              disabled={isCheckingReplies}
            >
              {isCheckingReplies ? (
                <Loader2 size={12} className="animate-spin" />
              ) : (
                <RefreshCw size={12} />
              )}
              Check for replies
            </Button>
          )}
          {canDraft && !hasOpenDraft && (
            <Button
              size="sm"
              onClick={() => handleDraft(hasSentInitial ? "followup" : "initial")}
              disabled={isDrafting !== null}
            >
              {isDrafting ? (
                <Loader2 size={12} className="animate-spin" />
              ) : (
                <Sparkles size={12} />
              )}
              {hasSentInitial ? "Draft follow-up" : "Draft outreach email"}
            </Button>
          )}
          </div>
        </div>

        {lead.messages.length === 0 ? (
          <p className="text-sm text-[var(--text-tertiary)]">
            No messages yet. Draft the first outreach email above.
          </p>
        ) : (
          <ul className="space-y-3">
            {lead.messages.map((message) => (
              <LeadMessageItem
                key={message.id}
                message={message}
                confirmation={confirmations.find((c) => c.id === message.crm_audit_id)}
                onConfirmationUpdated={(updated) =>
                  setConfirmations((prev) =>
                    prev.map((c) => (c.id === updated.id ? updated : c))
                  )
                }
              />
            ))}
          </ul>
        )}
      </section>
    </div>
  );
}

function LeadMessageItem({
  message,
  confirmation,
  onConfirmationUpdated,
}: {
  message: LeadMessage;
  confirmation: CrmConfirmation | undefined;
  onConfirmationUpdated: (updated: CrmConfirmation) => void;
}) {
  return (
    <li className="rounded-xl border border-[var(--border-default)] bg-[var(--bg-secondary)] p-4">
      <div className="flex items-center justify-between mb-2 text-[11px] text-[var(--text-tertiary)]">
        <span className="uppercase tracking-wide">
          {message.direction === "outbound" ? "You" : "Reply"} · {message.kind}
        </span>
        <span>{formatTimestamp(message.created_at)}</span>
      </div>
      {message.subject && (
        <p className="text-sm font-medium text-[var(--text-primary)] mb-1">
          {message.subject}
        </p>
      )}
      <p className="text-sm text-[var(--text-secondary)] whitespace-pre-wrap">
        {message.body}
      </p>
      {confirmation && confirmation.status === "pending" ? (
        <div className="mt-3">
          <ConfirmationCard confirmation={confirmation} onUpdated={onConfirmationUpdated} />
        </div>
      ) : null}
    </li>
  );
}
