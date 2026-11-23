"use client";

import Link from "next/link";
import { useEffect, useState } from "react";

import { MainContent } from "@/components/layout";
import { ErrorBanner } from "@/components/ui/ErrorBanner";
import { Button } from "@/components/ui/button";
import { apiClient } from "@/lib/api-client";
import {
  ORG_FUNCTIONS,
  type AdminProjectRow,
  type AdminSummary,
  type AuditRow,
  type OrgEventRow,
  type OrgFunction,
} from "@/lib/types";

const PAGE_SIZE = 25;
const SELECT_CLASS =
  "h-8 rounded-md border border-[var(--border-default)] bg-transparent px-2 text-sm text-[var(--text-primary)] outline-none focus-visible:ring-[3px] focus-visible:ring-[var(--accent-primary)]/30";

function functionLabel(value: OrgFunction | null): string {
  if (!value) return "";
  return ORG_FUNCTIONS.find((f) => f.value === value)?.label ?? value;
}

function nameOf(email: string | null | undefined): string {
  return email ? email.split("@")[0] : "Unassigned";
}

function who(email: string | null | undefined): string {
  return email ? email.split("@")[0] : "Someone";
}

function describeEvent(e: OrgEventRow): string {
  const d = e.detail as Record<string, unknown> & {
    function?: unknown;
    permission?: unknown;
    from?: unknown;
    to?: unknown;
    project?: string;
    projects_brought?: number;
    reassigned_projects?: number;
    for_a_specific_email?: boolean;
  };
  const actor = who(e.actor_email);
  const subject = who(e.subject_email);
  const change = (v: unknown) => {
    const c = v as { from?: string; to?: string } | undefined;
    return c ? `${c.from} → ${c.to}` : null;
  };
  switch (e.kind) {
    case "member_joined":
      return `${subject} joined as ${String(d.function ?? "member")}${
        d.projects_brought ? ` and brought ${d.projects_brought} project${d.projects_brought === 1 ? "" : "s"}` : ""
      }`;
    case "member_removed":
      return `${actor} removed ${subject}${
        d.reassigned_projects
          ? `; ${d.reassigned_projects} project${d.reassigned_projects === 1 ? "" : "s"} reassigned`
          : ""
      }`;
    case "member_updated": {
      const parts = [
        change(d.function) ? `function ${change(d.function)}` : null,
        change(d.permission) ? `access ${change(d.permission)}` : null,
      ].filter(Boolean);
      return `${actor} changed ${subject}: ${parts.join(", ")}`;
    }
    case "team_renamed":
      return `${actor} renamed the team from "${String(d.from)}" to "${String(d.to)}"`;
    case "invite_created":
      return `${actor} created an invite${d.function ? ` for ${String(d.function)}` : ""}${
        d.for_a_specific_email ? " (for one email address)" : ""
      }`;
    case "invite_revoked":
      return `${actor} revoked an invite`;
    case "project_reassigned":
      return `${actor} reassigned "${d.project ?? "a project"}" to ${subject}`;
    default:
      return `${actor}: ${e.kind.replace(/_/g, " ")}`;
  }
}

function ago(iso: string): string {
  const hours = (Date.now() - new Date(iso).getTime()) / 3_600_000;
  if (hours < 1) return "just now";
  if (hours < 24) return `${Math.round(hours)}h ago`;
  return `${Math.round(hours / 24)}d ago`;
}

function Stat({ label, value, hint }: { label: string; value: number; hint?: string }) {
  return (
    <div className="rounded-lg border border-[var(--border-default)] p-4">
      <p className="text-2xl font-semibold text-[var(--text-primary)]">{value}</p>
      <p className="text-sm text-[var(--text-secondary)]">{label}</p>
      {hint && <p className="mt-1 text-xs text-[var(--text-tertiary)]">{hint}</p>}
    </div>
  );
}

export default function TeamOverviewPage() {
  const [tab, setTab] = useState<"projects" | "audit" | "changes">("projects");
  const [summary, setSummary] = useState<AdminSummary | null>(null);
  const [rows, setRows] = useState<AdminProjectRow[]>([]);
  const [total, setTotal] = useState(0);
  const [offset, setOffset] = useState(0);
  const [owner, setOwner] = useState("");
  const [quietOnly, setQuietOnly] = useState(false);
  const [audit, setAudit] = useState<AuditRow[]>([]);
  const [auditTotal, setAuditTotal] = useState(0);
  const [events, setEvents] = useState<OrgEventRow[]>([]);
  const [eventsTotal, setEventsTotal] = useState(0);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    const load = async () => {
      try {
        const [s, list] = await Promise.all([
          apiClient.admin.summary(),
          apiClient.admin.projects({
            owner_user_id: owner || undefined,
            quiet_only: quietOnly,
            limit: PAGE_SIZE,
            offset,
          }),
        ]);
        if (cancelled) return;
        setSummary(s);
        setRows(list.items);
        setTotal(list.total);
        setError(null);
      } catch (e) {
        if (cancelled) return;
        setError(
          e instanceof Error ? e.message : "Could not load the team overview."
        );
      }
    };
    void load();
    return () => {
      cancelled = true;
    };
  }, [owner, quietOnly, offset]);

  useEffect(() => {
    if (tab !== "changes") return;
    let cancelled = false;
    const load = async () => {
      try {
        const out = await apiClient.admin.events({ limit: PAGE_SIZE });
        if (cancelled) return;
        setEvents(out.items);
        setEventsTotal(out.total);
        setError(null);
      } catch (e) {
        if (cancelled) return;
        setError(e instanceof Error ? e.message : "Could not load the team changes.");
      }
    };
    void load();
    return () => {
      cancelled = true;
    };
  }, [tab]);

  useEffect(() => {
    if (tab !== "audit") return;
    let cancelled = false;
    const load = async () => {
      try {
        const out = await apiClient.admin.audit({ limit: PAGE_SIZE });
        if (cancelled) return;
        setAudit(out.items);
        setAuditTotal(out.total);
        setError(null);
      } catch (e) {
        if (cancelled) return;
        setError(
          e instanceof Error ? e.message : "Could not load the audit log."
        );
      }
    };
    void load();
    return () => {
      cancelled = true;
    };
  }, [tab]);

  return (
    <MainContent>
      <h1 className="text-2xl font-semibold text-[var(--text-primary)]">
        Team overview
      </h1>
      <p className="mt-1 mb-6 text-sm text-[var(--text-secondary)]">
        Every project your team works, who owns it, and what has gone quiet.
        Read-only.
      </p>

      {error && <ErrorBanner message={error} className="mb-4" />}

      {summary && (
        <div className="mb-6 grid grid-cols-1 gap-3 sm:grid-cols-3">
          <Stat label="Projects" value={summary.projects} />
          <Stat
            label="Gone quiet"
            value={summary.quiet}
            hint={`No activity for ${summary.quiet_after_days}+ days`}
          />
          <Stat
            label="Handed off in the last 30 days"
            value={summary.handed_off_last_30_days}
          />
        </div>
      )}

      <div className="mb-4 flex gap-2" role="tablist">
        {(["projects", "audit", "changes"] as const).map((t) => (
          <Button
            key={t}
            role="tab"
            aria-selected={tab === t}
            size="sm"
            variant={tab === t ? "secondary" : "ghost"}
            onClick={() => setTab(t)}
          >
            {t === "projects" ? "Projects" : t === "audit" ? "Audit log" : "Team changes"}
          </Button>
        ))}
      </div>

      {tab === "projects" && (
        <>
          <div className="mb-3 flex flex-wrap items-center gap-3">
            <select
              aria-label="Filter by owner"
              className={SELECT_CLASS}
              value={owner}
              onChange={(e) => {
                setOwner(e.target.value);
                setOffset(0);
              }}
            >
              <option value="">All owners</option>
              {summary?.by_owner
                .filter((o) => o.user_id)
                .map((o) => (
                  <option key={o.user_id!} value={o.user_id!}>
                    {nameOf(o.email)} ({o.projects})
                  </option>
                ))}
            </select>
            <label className="flex items-center gap-2 text-sm text-[var(--text-secondary)]">
              <input
                type="checkbox"
                checked={quietOnly}
                onChange={(e) => {
                  setQuietOnly(e.target.checked);
                  setOffset(0);
                }}
              />
              Only quiet projects
            </label>
          </div>

          <div className="divide-y divide-[var(--border-default)] rounded-lg border border-[var(--border-default)]">
            {rows.length === 0 && (
              <p className="p-4 text-sm text-[var(--text-secondary)]">
                No projects match.
              </p>
            )}
            {rows.map((p) => (
              <Link
                key={p.id}
                href={`/overview/${p.id}`}
                className="flex flex-wrap items-center gap-3 px-4 py-3 hover:bg-[var(--bg-tertiary)]"
              >
                <div className="min-w-0 flex-1">
                  <p className="truncate text-sm font-medium text-[var(--text-primary)]">
                    {p.name}
                    {p.company_name ? ` · ${p.company_name}` : ""}
                  </p>
                  <p className="text-xs text-[var(--text-secondary)]">
                    {nameOf(p.owner_email)}
                    {p.owner_function ? ` · ${functionLabel(p.owner_function)}` : ""}
                    {p.member_count > 1 ? ` · ${p.member_count} people` : ""}
                  </p>
                </div>
                {p.last_handoff_at && (
                  <span className="text-xs text-[var(--text-secondary)]">
                    handed off {ago(p.last_handoff_at)}
                  </span>
                )}
                <span
                  className={
                    p.is_quiet
                      ? "text-xs font-medium text-amber-600 dark:text-amber-400"
                      : "text-xs text-[var(--text-secondary)]"
                  }
                >
                  {p.is_quiet ? "Quiet · " : ""}
                  {ago(p.last_activity_at)}
                </span>
              </Link>
            ))}
          </div>

          {total > PAGE_SIZE && (
            <div className="mt-3 flex items-center justify-between text-sm text-[var(--text-secondary)]">
              <span>
                {offset + 1}–{Math.min(offset + PAGE_SIZE, total)} of {total}
              </span>
              <div className="flex gap-2">
                <Button
                  size="sm"
                  variant="outline"
                  disabled={offset === 0}
                  onClick={() => setOffset(Math.max(0, offset - PAGE_SIZE))}
                >
                  Previous
                </Button>
                <Button
                  size="sm"
                  variant="outline"
                  disabled={offset + PAGE_SIZE >= total}
                  onClick={() => setOffset(offset + PAGE_SIZE)}
                >
                  Next
                </Button>
              </div>
            </div>
          )}
        </>
      )}

      {tab === "changes" && (
        <>
          <p className="mb-3 text-xs text-[var(--text-secondary)]">
            Who joined, left or changed role, reassigned projects, renamed the team, and handled
            invites.
          </p>
          <div className="divide-y divide-[var(--border-default)] rounded-lg border border-[var(--border-default)]">
            {events.length === 0 && (
              <p className="p-4 text-sm text-[var(--text-secondary)]">No changes yet.</p>
            )}
            {events.map((e) => (
              <div key={e.id} className="flex flex-wrap items-center gap-3 px-4 py-2 text-sm">
                <span className="min-w-0 flex-1 text-[var(--text-primary)]">{describeEvent(e)}</span>
                <span className="text-xs text-[var(--text-secondary)]">{ago(e.created_at)}</span>
              </div>
            ))}
          </div>
          {eventsTotal > events.length && (
            <p className="mt-2 text-xs text-[var(--text-secondary)]">
              Showing the latest {events.length} of {eventsTotal}.
            </p>
          )}
        </>
      )}

      {tab === "audit" && (
        <>
          <p className="mb-3 text-xs text-[var(--text-secondary)]">
            Actions the assistant proposed and what happened. Contents of drafts
            are not shown.
          </p>
          <div className="divide-y divide-[var(--border-default)] rounded-lg border border-[var(--border-default)]">
            {audit.length === 0 && (
              <p className="p-4 text-sm text-[var(--text-secondary)]">
                Nothing yet.
              </p>
            )}
            {audit.map((a) => (
              <div key={a.id} className="flex flex-wrap items-center gap-3 px-4 py-2 text-sm">
                <span className="min-w-0 flex-1 truncate text-[var(--text-primary)]">
                  {nameOf(a.actor_email)} · {a.provider} {a.action.replace(/_/g, " ")}
                  {a.deal_name ? ` · ${a.deal_name}` : ""}
                </span>
                <span className="text-xs capitalize text-[var(--text-secondary)]">
                  {a.status}
                </span>
                <span className="text-xs text-[var(--text-secondary)]">
                  {ago(a.created_at)}
                </span>
              </div>
            ))}
          </div>
          {auditTotal > audit.length && (
            <p className="mt-2 text-xs text-[var(--text-secondary)]">
              Showing the latest {audit.length} of {auditTotal}.
            </p>
          )}
        </>
      )}
    </MainContent>
  );
}
