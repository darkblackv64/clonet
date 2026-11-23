"use client";

import { ArrowLeft } from "lucide-react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { useCallback, useEffect, useState } from "react";

import { MainContent } from "@/components/layout";
import { ErrorBanner } from "@/components/ui/ErrorBanner";
import { Button } from "@/components/ui/button";
import { apiClient } from "@/lib/api-client";
import { ORG_FUNCTIONS, type AdminProjectDetail, type OrgMemberInfo } from "@/lib/types";

type Fact = { label: string; value: string };

/** A readable summary of the CRM part of a project's memory (no emails or raw JSON). */
function crmFacts(memory: Record<string, unknown> | null): Fact[] {
  const out: Fact[] = [];
  const source = (memory?.hubspot ?? memory?.salesforce) as
    | Record<string, unknown>
    | undefined;
  if (!source) return out;
  const deals = (source.deals ?? source.opportunities ?? []) as Record<string, unknown>[];
  // A company can have several deals. Describe the open one closing soonest; only
  // when nothing is open, fall back to the first (closed) one.
  const open = deals.filter((d) => !d.is_closed);
  const closeKey = (d: Record<string, unknown>) =>
    String(d.close_date ?? d.closedate ?? "9999-12-31");
  const deal = open.length
    ? [...open].sort((a, b) => closeKey(a).localeCompare(closeKey(b)))[0]
    : deals[0];
  if (open.length > 1) {
    const total = open.reduce((n, d) => n + (typeof d.amount === "number" ? d.amount : 0), 0);
    out.push({ label: "Open deals", value: `${open.length} · $${total.toLocaleString()} in total` });
  }
  if (deal) {
    const stage = deal.stage_label ?? deal.stage_name ?? deal.stage;
    if (stage) out.push({ label: "Stage", value: String(stage) });
    if (typeof deal.amount === "number")
      out.push({ label: "Amount", value: `$${deal.amount.toLocaleString()}` });
    if (deal.close_date) out.push({ label: "Close date", value: String(deal.close_date) });
    if (deal.description) out.push({ label: "CRM note", value: String(deal.description) });
  }
  const company = ((source.companies ?? source.accounts ?? []) as Record<string, unknown>[])[0];
  if (company) {
    const bits = [company.industry, company.employee_count ? `${company.employee_count} people` : null]
      .filter(Boolean)
      .join(" · ");
    if (bits) out.push({ label: "Company", value: bits });
  }
  const contacts = (source.contacts ?? []) as Record<string, unknown>[];
  if (contacts.length)
    out.push({
      label: "Contacts",
      value: contacts
        .slice(0, 4)
        .map((c) => [c.name, c.title].filter(Boolean).join(", "))
        .join(" · "),
    });
  return out;
}

function nameOf(email: string | null | undefined): string {
  return email ? email.split("@")[0] : "Teammate";
}

export default function AdminProjectPage() {
  const params = useParams<{ id: string }>();
  const [project, setProject] = useState<AdminProjectDetail | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [roster, setRoster] = useState<OrgMemberInfo[]>([]);
  const [target, setTarget] = useState("");
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState<string | null>(null);

  const load = useCallback(async () => {
    if (!params?.id) return;
    try {
      const [p, org] = await Promise.all([
        apiClient.admin.project(params.id),
        apiClient.org.get(),
      ]);
      setProject(p);
      setRoster(org.members);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not load the project.");
    }
  }, [params?.id]);

  useEffect(() => {
    void load();
  }, [load]);

  const owner = project?.members.find((m) => m.role === "owner");
  const candidates = roster.filter((r) => r.user_id !== owner?.user_id);

  const reassign = async () => {
    if (!params?.id || !target) return;
    setBusy(true);
    setNotice(null);
    try {
      await apiClient.admin.reassign(params.id, {
        to_user_id: target,
        note: note.trim() || null,
      });
      setTarget("");
      setNote("");
      setNotice("Project reassigned. The previous owner stays on it as a collaborator.");
      await load();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not reassign the project.");
    } finally {
      setBusy(false);
    }
  };

  const emailById = new Map(project?.members.map((m) => [m.user_id, m.email]));

  return (
    <MainContent>
      <Link
        href="/overview"
        className="mb-4 inline-flex items-center gap-1.5 text-sm text-[var(--text-secondary)] hover:text-[var(--text-primary)]"
      >
        <ArrowLeft size={14} />
        Team overview
      </Link>

      {error && <ErrorBanner message={error} />}
      {!project && !error && (
        <p className="text-sm text-[var(--text-secondary)]">Loading…</p>
      )}

      {project && (
        <>
          <h1 className="text-2xl font-semibold text-[var(--text-primary)]">
            {project.name}
          </h1>
          <p className="mt-1 text-sm text-[var(--text-secondary)]">
            {project.company_name ?? "No company"} ·{" "}
            <span className={project.is_quiet ? "text-amber-600 dark:text-amber-400" : ""}>
              {project.is_quiet ? "Gone quiet" : "Active"}
            </span>{" "}
            · read-only view
          </p>

          <section className="mt-6">
            <h2 className="mb-2 text-sm font-medium text-[var(--text-primary)]">Team</h2>
            <ul className="space-y-1 text-sm text-[var(--text-primary)]">
              {project.members.map((m) => (
                <li key={m.user_id}>
                  {nameOf(m.email)}
                  {m.function && (
                    <span className="ml-2 text-xs text-[var(--text-secondary)]">
                      {ORG_FUNCTIONS.find((f) => f.value === m.function)?.label}
                    </span>
                  )}
                  <span className="ml-2 text-xs capitalize text-[var(--text-secondary)]">
                    {m.role}
                  </span>
                </li>
              ))}
            </ul>
          </section>

          <section className="mt-6 rounded-lg border border-[var(--border-default)] p-4">
            <h2 className="mb-2 text-sm font-medium text-[var(--text-primary)]">
              Reassign this project
            </h2>
            {notice && (
              <p role="status" className="mb-2 text-sm text-[var(--text-primary)]">
                {notice}
              </p>
            )}
            <div className="flex flex-wrap items-center gap-2">
              <select
                aria-label="New owner"
                className="h-8 rounded-md border border-[var(--border-default)] bg-transparent px-2 text-sm text-[var(--text-primary)]"
                value={target}
                onChange={(e) => setTarget(e.target.value)}
              >
                <option value="">Choose the new owner…</option>
                {candidates.map((r) => (
                  <option key={r.user_id} value={r.user_id}>
                    {nameOf(r.email)}
                    {r.function
                      ? ` · ${ORG_FUNCTIONS.find((f) => f.value === r.function)?.label ?? r.function}`
                      : ""}
                  </option>
                ))}
              </select>
              <input
                aria-label="Note for the new owner"
                className="h-8 min-w-[220px] flex-1 rounded-md border border-[var(--border-default)] bg-transparent px-2 text-sm text-[var(--text-primary)]"
                placeholder="Note for the new owner (optional)"
                maxLength={2000}
                value={note}
                onChange={(e) => setNote(e.target.value)}
              />
              <Button size="sm" disabled={busy || !target} onClick={() => void reassign()}>
                Reassign
              </Button>
            </div>
            <p className="mt-2 text-xs text-[var(--text-secondary)]">
              Use this when someone leaves, is out, or a deal needs a different owner. The
              handoff history records that an admin did it.
            </p>
          </section>

          {project.handoffs.length > 0 && (
            <section className="mt-6">
              <h2 className="mb-2 text-sm font-medium text-[var(--text-primary)]">
                Handoffs
              </h2>
              <ul className="space-y-2 text-sm text-[var(--text-primary)]">
                {project.handoffs.map((h) => (
                  <li key={h.id}>
                    {nameOf(emailById.get(h.from_user_id))} →{" "}
                    {nameOf(emailById.get(h.to_user_id))}
                    <span className="ml-2 text-xs text-[var(--text-secondary)]">
                      {new Date(h.created_at).toLocaleDateString()}
                    </span>
                    {h.note && (
                      <p className="text-xs text-[var(--text-secondary)]">{h.note}</p>
                    )}
                  </li>
                ))}
              </ul>
            </section>
          )}

          <section className="mt-6">
            <h2 className="mb-2 text-sm font-medium text-[var(--text-primary)]">
              Shared memory
            </h2>
            {project.memory && Object.keys(project.memory).length > 0 ? (
              <>
                {crmFacts(project.memory).length > 0 && (
                  <dl className="grid grid-cols-[110px_1fr] gap-x-4 gap-y-1.5 text-sm">
                    {crmFacts(project.memory).map((f) => (
                      <div key={f.label} className="contents">
                        <dt className="text-[var(--text-secondary)]">{f.label}</dt>
                        <dd className="text-[var(--text-primary)]">{f.value}</dd>
                      </div>
                    ))}
                  </dl>
                )}
                <details className="mt-3">
                  <summary className="cursor-pointer text-xs text-[var(--text-secondary)]">
                    Show the raw data
                  </summary>
                  <pre className="mt-2 max-h-[420px] overflow-auto rounded-lg border border-[var(--border-default)] p-3 text-xs text-[var(--text-primary)]">
                    {JSON.stringify(project.memory, null, 2)}
                  </pre>
                </details>
              </>
            ) : (
              <p className="text-sm text-[var(--text-secondary)]">
                No memory yet.
              </p>
            )}
            <p className="mt-2 text-xs text-[var(--text-secondary)]">
              CRM facts only. Contact emails and phone numbers are not shown here, and email
              and Slack content is never stored; only how many matches were found.
            </p>
          </section>
        </>
      )}
    </MainContent>
  );
}
