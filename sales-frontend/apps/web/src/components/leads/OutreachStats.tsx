"use client";

import { useEffect, useState } from "react";

import { apiClient } from "@/lib/api-client";
import type { LeadOutreachStats } from "@/lib/types";

function pct(part: number, whole: number): string {
  return whole ? `${Math.round((part / whole) * 100)}%` : "–";
}

/**
 * How outreach is going, in numbers you can quote: of the leads you actually
 * emailed, how many replied, how many said yes. Hidden until the first send.
 * `refreshKey` changes whenever the backlog reloads.
 */
export function OutreachStats({ refreshKey }: { refreshKey: unknown }) {
  const [stats, setStats] = useState<LeadOutreachStats | null>(null);

  useEffect(() => {
    let active = true;
    apiClient.leads
      .stats()
      .then((s) => active && setStats(s))
      .catch(() => active && setStats(null)); // numbers are a bonus; never block the page
    return () => {
      active = false;
    };
  }, [refreshKey]);

  if (!stats || stats.contacted === 0) return null;
  const items: { label: string; value: string; hint: string }[] = [
    { label: "Contacted", value: String(stats.contacted), hint: "Leads whose first email was sent" },
    { label: "Replied", value: `${stats.replied} (${pct(stats.replied, stats.contacted)})`, hint: "Any reply, of those contacted" },
    { label: "Positive", value: `${stats.positive} (${pct(stats.positive, stats.contacted)})`, hint: "Replied interested or proposed a time (became a deal)" },
    { label: "Said no", value: String(stats.negative), hint: "Declined or opted out after replying" },
    { label: "Bounced", value: String(stats.bounced), hint: "Email could not be delivered" },
    { label: "Follow-ups sent", value: String(stats.followups_sent), hint: "Approved follow-up emails" },
  ];
  return (
    <section
      aria-label="Outreach results"
      className="mb-4 grid grid-cols-2 gap-px overflow-hidden rounded-xl border border-[var(--border-default)] bg-[var(--border-default)] sm:grid-cols-3 lg:grid-cols-6"
    >
      {items.map((item) => (
        <div key={item.label} title={item.hint} className="bg-[var(--bg-secondary)] px-4 py-3">
          <div className="text-xs font-medium uppercase tracking-wider text-[var(--text-tertiary)]">{item.label}</div>
          <div className="mt-1 text-lg font-semibold text-[var(--text-primary)]">{item.value}</div>
        </div>
      ))}
    </section>
  );
}
