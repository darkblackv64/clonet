"use client";

import { Loader2 } from "lucide-react";
import { useCallback, useEffect, useState } from "react";

import { Button } from "@/components/ui/button";
import { ErrorBanner } from "@/components/ui/ErrorBanner";
import { apiClient } from "@/lib/api-client";
import type { LeadWithMessages } from "@/lib/types";

// Leads whose latest reply reads as a "no" are paused (nothing is sent to them)
// until the rep says: stop contacting, or keep going.
export function PausedLeadsPanel() {
  const [leads, setLeads] = useState<LeadWithMessages[]>([]);
  const [busyId, setBusyId] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      const paused = await apiClient.leads.list({ status: "awaiting_decision", limit: 50 });
      const detailed = await Promise.all(paused.map((lead) => apiClient.leads.get(lead.id)));
      setLeads(detailed);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load paused leads");
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  async function decide(leadId: string, action: "stop" | "continue") {
    setBusyId(leadId);
    setError(null);
    try {
      await apiClient.leads.decide(leadId, action);
      setLeads((prev) => prev.filter((lead) => lead.id !== leadId));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to save your decision");
    } finally {
      setBusyId(null);
    }
  }

  if (leads.length === 0 && !error) return null;

  return (
    <section className="mb-6 rounded-xl border border-amber-500/30 bg-amber-500/5 p-4">
      <h2 className="text-sm font-semibold text-[var(--text-primary)]">
        Needs your decision ({leads.length})
      </h2>
      <p className="mt-1 mb-3 text-xs text-[var(--text-tertiary)]">
        These leads replied with something that reads like a no. Nothing is sent to them until you
        choose. Stopping blocks them for good; keeping going turns them into a project.
      </p>
      {error && <ErrorBanner message={error} className="mb-3" />}
      <ul className="space-y-3">
        {leads.map((lead) => {
          const reply = [...lead.messages].reverse().find((m) => m.direction === "inbound");
          const busy = busyId === lead.id;
          return (
            <li
              key={lead.id}
              className="rounded-lg border border-[var(--border-default)] bg-[var(--bg-secondary)] p-3"
            >
              <p className="text-sm font-medium text-[var(--text-primary)]">
                {lead.name}
                {lead.company_name && (
                  <span className="font-normal text-[var(--text-tertiary)]"> · {lead.company_name}</span>
                )}
              </p>
              <p className="mt-2 whitespace-pre-wrap rounded-md bg-[var(--bg-primary)] p-2 text-xs text-[var(--text-secondary)]">
                {reply ? reply.body.slice(0, 600) : "(reply text not found)"}
              </p>
              <div className="mt-3 flex gap-2">
                <Button size="sm" variant="outline" disabled={busy} onClick={() => decide(lead.id, "stop")}>
                  Stop contacting
                </Button>
                <Button size="sm" disabled={busy} onClick={() => decide(lead.id, "continue")}>
                  {busy && <Loader2 size={12} className="animate-spin" />}
                  Keep going
                </Button>
              </div>
            </li>
          );
        })}
      </ul>
    </section>
  );
}
