"use client";

import { ListChecks, Loader2, RefreshCw, ShieldCheck, Users } from "lucide-react";
import { useEffect, useState } from "react";

import { CsvFormatHint } from "@/components/leads/CsvFormatHint";
import { CsvImportButton } from "@/components/leads/CsvImportButton";
import { LeadDetailPanel } from "@/components/leads/LeadDetailPanel";
import { LeadStatusBadge } from "@/components/leads/LeadStatusBadge";
import { OutreachStats } from "@/components/leads/OutreachStats";
import { MainContent } from "@/components/layout";
import { Button } from "@/components/ui/button";
import { Drawer } from "@/components/ui/Drawer";
import { ErrorBanner } from "@/components/ui/ErrorBanner";
import { SkeletonTableRow } from "@/components/ui/skeleton";
import { apiClient } from "@/lib/api-client";
import { groupSkips } from "@/lib/import-skips";
import type {
  Lead,
  LeadBulkReplyCheckResult,
  LeadImportResult,
  LeadStatus,
} from "@/lib/types";

const STATUS_FILTERS: { value: LeadStatus | "all"; label: string }[] = [
  { value: "all", label: "All" },
  { value: "new", label: "New" },
  { value: "ready", label: "Ready" },
  { value: "pending_approval", label: "Pending approval" },
  { value: "sent", label: "Sent" },
  { value: "replied", label: "Replied" },
  { value: "awaiting_decision", label: "Needs your decision" },
  { value: "converted", label: "Converted" },
  { value: "invalid_email", label: "Invalid email" },
  { value: "do_not_contact", label: "Do not contact" },
];

// Rows fetched per load. The backend defaults to 50, so we ask for more
// explicitly and tell the user when the list is cut off.
const LEAD_PAGE_SIZE = 1000;

function relativeTime(iso: string | null): string {
  if (!iso) return "never";
  const diffMs = Date.now() - new Date(iso).getTime();
  const minutes = Math.round(diffMs / 60_000);
  if (minutes < 1) return "just now";
  if (minutes < 60) return `${minutes}m ago`;
  const hours = Math.round(minutes / 60);
  if (hours < 24) return `${hours}h ago`;
  const days = Math.round(hours / 24);
  return `${days}d ago`;
}

export default function BacklogPage() {
  const [leads, setLeads] = useState<Lead[]>([]);
  const [statusFilter, setStatusFilter] = useState<LeadStatus | "all">("all");
  const [isLoading, setIsLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [isVerifying, setIsVerifying] = useState(false);
  const [isPrioritizing, setIsPrioritizing] = useState(false);
  const [isCheckingReplies, setIsCheckingReplies] = useState(false);
  const [importSummary, setImportSummary] = useState<LeadImportResult | null>(null);
  const [replyCheckSummary, setReplyCheckSummary] =
    useState<LeadBulkReplyCheckResult | null>(null);
  const [openLeadId, setOpenLeadId] = useState<string | null>(null);

  const load = async (status: LeadStatus | "all") => {
    setIsLoading(true);
    setError(null);
    try {
      const rows = await apiClient.leads.list({
        status: status === "all" ? undefined : status,
        limit: LEAD_PAGE_SIZE,
      });
      setLeads(rows);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load backlog");
    } finally {
      setIsLoading(false);
    }
  };

  useEffect(() => {
    void load(statusFilter);
  }, [statusFilter]);

  async function handleVerify() {
    setIsVerifying(true);
    setError(null);
    try {
      await apiClient.leads.verify();
      await load(statusFilter);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Verification failed");
    } finally {
      setIsVerifying(false);
    }
  }

  async function handlePrioritize() {
    setIsPrioritizing(true);
    setError(null);
    try {
      await apiClient.leads.prioritize();
      await load(statusFilter);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Prioritization failed");
    } finally {
      setIsPrioritizing(false);
    }
  }

  async function handleCheckReplies() {
    setIsCheckingReplies(true);
    setError(null);
    setReplyCheckSummary(null);
    try {
      const result = await apiClient.leads.checkAllReplies();
      setReplyCheckSummary(result);
      await load(statusFilter);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Checking for replies failed");
    } finally {
      setIsCheckingReplies(false);
    }
  }

  function openLead(id: string) {
    setOpenLeadId(id);
    // Shallow URL update only — keeps the list mounted (no page nav/flash),
    // just makes the open lead bookmarkable/shareable/refreshable.
    window.history.pushState(null, "", `/backlog/${id}`);
  }

  function closeLead() {
    setOpenLeadId(null);
    window.history.pushState(null, "", "/backlog");
    void load(statusFilter);
  }

  return (
    <MainContent className="pt-10">
      <div className="flex flex-wrap items-start justify-between gap-4 mb-6">
        <div>
          <h1 className="text-2xl font-semibold text-[var(--text-primary)]">
            Backlog
          </h1>
          <p className="text-sm text-[var(--text-tertiary)] mt-1">
            The leads Clonet is working through for you — import, verify, prioritize,
            then draft outreach. Every send still needs your approval in the Inbox.
          </p>
        </div>
        <CsvImportButton onImported={setImportSummary} />
      </div>

      <OutreachStats refreshKey={leads} />

      <CsvFormatHint />

      {importSummary && (
        <div className="mb-4 text-sm rounded-md border border-[var(--border-default)] bg-[var(--bg-secondary)] p-3 flex items-start justify-between gap-3">
          <div>
          <p className="text-[var(--text-secondary)]">
            Imported <strong>{importSummary.imported.length}</strong> of{" "}
            {importSummary.total_rows} rows
            {importSummary.duplicates > 0 && (
              <> · {importSummary.duplicates} already in backlog</>
            )}
            {importSummary.skipped.length > 0 && (
              <> · {importSummary.skipped.length} skipped</>
            )}
          </p>
          {importSummary.skipped.length > 0 && (
            <ul className="mt-1 text-xs text-[var(--text-tertiary)] list-disc pl-4">
              {groupSkips(importSummary.skipped).map((g) => (
                <li key={g.reason}>
                  {g.count} × {g.reason} (rows {g.rows.join(", ")}
                  {g.count > g.rows.length ? ", …" : ""})
                </li>
              ))}
            </ul>
          )}
          </div>
          <button
            type="button"
            onClick={() => {
              setImportSummary(null);
              void load(statusFilter);
            }}
            className="text-xs text-[var(--text-tertiary)] hover:text-[var(--text-primary)] shrink-0"
          >
            Dismiss
          </button>
        </div>
      )}

      <div className="flex flex-wrap items-center gap-2 mb-5">
        <Button variant="outline" size="sm" onClick={handleVerify} disabled={isVerifying}>
          {isVerifying ? (
            <Loader2 size={12} className="animate-spin" />
          ) : (
            <ShieldCheck size={12} />
          )}
          Verify new leads
        </Button>
        <Button variant="outline" size="sm" onClick={handlePrioritize} disabled={isPrioritizing}>
          {isPrioritizing ? (
            <Loader2 size={12} className="animate-spin" />
          ) : (
            <ListChecks size={12} />
          )}
          Re-prioritize queue
        </Button>
        <Button
          variant="outline"
          size="sm"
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

        <div className="ml-auto flex flex-wrap gap-1">
          {STATUS_FILTERS.map((option) => (
            <button
              key={option.value}
              type="button"
              onClick={() => setStatusFilter(option.value)}
              className={`px-2.5 py-1 text-xs rounded-full border transition-colors ${
                statusFilter === option.value
                  ? "border-[var(--accent-primary)] text-[var(--accent-primary)] bg-[var(--accent-primary)]/10"
                  : "border-[var(--border-default)] text-[var(--text-tertiary)] hover:text-[var(--text-primary)]"
              }`}
            >
              {option.label}
            </button>
          ))}
        </div>
      </div>

      {replyCheckSummary && (
        <div className="mb-4 text-sm rounded-md border border-[var(--border-default)] bg-[var(--bg-secondary)] p-3 flex items-start justify-between gap-3">
          <p className="text-[var(--text-secondary)]">
            Checked <strong>{replyCheckSummary.leads_checked}</strong> lead
            {replyCheckSummary.leads_checked === 1 ? "" : "s"} ·{" "}
            {replyCheckSummary.leads_with_new_replies} had new replies
          </p>
          <button
            type="button"
            onClick={() => setReplyCheckSummary(null)}
            className="text-xs text-[var(--text-tertiary)] hover:text-[var(--text-primary)] shrink-0"
          >
            Dismiss
          </button>
        </div>
      )}

      {error && <ErrorBanner message={error} className="mb-4" />}

      {isLoading ? (
        <div className="overflow-hidden rounded-xl border border-[var(--border-default)]">
          <table className="w-full text-sm">
            <thead className="bg-[var(--bg-tertiary)] text-left text-[11px] uppercase tracking-wider text-[var(--text-tertiary)]">
              <tr>
                <th className="px-4 py-2 font-medium">Lead</th>
                <th className="px-4 py-2 font-medium">Company</th>
                <th className="px-4 py-2 font-medium">Status</th>
                <th className="px-4 py-2 font-medium">Last contacted</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[var(--border-default)]">
              {Array.from({ length: 6 }).map((_, index) => (
                <SkeletonTableRow key={index} />
              ))}
            </tbody>
          </table>
        </div>
      ) : leads.length === 0 ? (
        <div className="text-center py-16 border border-dashed border-[var(--border-default)] rounded-xl">
          <Users size={32} className="mx-auto mb-3 text-[var(--text-tertiary)]" />
          <p className="text-sm text-[var(--text-secondary)]">
            {statusFilter === "all"
              ? "No leads yet — import a backlog CSV to get started."
              : "No leads match this filter."}
          </p>
        </div>
      ) : (
        <>
        {leads.length >= LEAD_PAGE_SIZE && (
          <p className="mb-2 text-xs text-[var(--text-secondary)]">
            Showing the first {LEAD_PAGE_SIZE} leads. Use the status filter to narrow the list.
          </p>
        )}
        <div className="overflow-hidden rounded-xl border border-[var(--border-default)]">
          <table className="w-full text-sm">
            <thead className="bg-[var(--bg-tertiary)] text-left text-[11px] uppercase tracking-wider text-[var(--text-tertiary)]">
              <tr>
                <th className="px-4 py-2 font-medium">Lead</th>
                <th className="px-4 py-2 font-medium">Company</th>
                <th className="px-4 py-2 font-medium">Status</th>
                <th className="px-4 py-2 font-medium">Last contacted</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[var(--border-default)]">
              {leads.map((lead) => (
                <tr
                  key={lead.id}
                  onClick={() => openLead(lead.id)}
                  className="cursor-pointer hover:bg-[var(--bg-tertiary)]/60 transition-colors"
                >
                  <td className="px-4 py-3">
                    <span className="font-medium text-[var(--text-primary)]">
                      {lead.name}
                    </span>
                    <p className="text-xs text-[var(--text-tertiary)]">{lead.email}</p>
                  </td>
                  <td className="px-4 py-3 text-[var(--text-secondary)]">
                    {lead.company_name || "—"}
                  </td>
                  <td className="px-4 py-3">
                    <LeadStatusBadge status={lead.status} />
                  </td>
                  <td className="px-4 py-3 text-[var(--text-tertiary)]">
                    {relativeTime(lead.last_contacted_at)}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        </>
      )}

      <Drawer
        open={openLeadId !== null}
        onClose={closeLead}
        title="Lead"
        ariaLabel="Lead detail"
        width="lg"
      >
        {openLeadId && <LeadDetailPanel leadId={openLeadId} onClose={closeLead} />}
      </Drawer>
    </MainContent>
  );
}
