"use client";

import { Mail, Trash2 } from "lucide-react";
import Link from "next/link";
import { useCallback, useEffect, useState } from "react";

import { ConfirmationCard } from "@/components/chat/ConfirmationCard";
import { ErrorBanner } from "@/components/ui/ErrorBanner";
import { Button } from "@/components/ui/button";
import { apiClient } from "@/lib/api-client";
import type { ContextItem, CrmConfirmation, Deal } from "@/lib/types";

const COLLAPSED_COUNT = 6;

export interface ProjectContextPanelProps {
  deal: Deal;
}

/**
 * The project's shared timeline: short summaries people chose to share from their
 * own email. Each person's inbox stays private; this is only what they approved.
 */
export function ProjectContextPanel({ deal }: ProjectContextPanelProps) {
  const [items, setItems] = useState<ContextItem[]>([]);
  const [loaded, setLoaded] = useState(false);
  const [gmailConnected, setGmailConnected] = useState<boolean | null>(null);
  const [days, setDays] = useState(30);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [card, setCard] = useState<CrmConfirmation | null>(null);
  const [showAll, setShowAll] = useState(false);

  const isOwner = deal.my_role === "owner";

  const load = useCallback(async () => {
    try {
      setItems(await apiClient.deals.context(deal.id));
      setError(null);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not load the shared context.");
    } finally {
      setLoaded(true);
    }
  }, [deal.id]);

  useEffect(() => {
    void load();
    apiClient.integrations
      .status("gmail")
      .then((s) => setGmailConnected(s.connected))
      .catch(() => setGmailConnected(null));
  }, [load]);

  const startShare = async () => {
    setBusy(true);
    setMessage(null);
    setError(null);
    setCard(null);
    try {
      const out = await apiClient.deals.shareEmailContext(deal.id, days);
      if (out.empty) setMessage(out.message);
      else setCard(out.confirmation);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not prepare the summaries.");
    } finally {
      setBusy(false);
    }
  };

  const remove = async (id: string) => {
    try {
      await apiClient.deals.removeContext(deal.id, id);
      await load();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not remove that item.");
    }
  };

  const visible = showAll ? items : items.slice(0, COLLAPSED_COUNT);

  return (
    <section className="mt-6 rounded-lg border border-[var(--border-default)] p-4">
      <h2 className="mb-1 text-sm font-medium text-[var(--text-primary)]">Shared context</h2>
      <p className="mb-3 text-xs text-[var(--text-secondary)]">
        Short summaries teammates chose to share from their own email, so everyone&apos;s
        assistant knows what the customer has been told. Nobody&apos;s inbox is shared, only
        what they approve here.
      </p>

      {error && <ErrorBanner message={error} className="mb-3" />}
      {message && (
        <p role="status" className="mb-3 text-sm text-[var(--text-primary)]">
          {message}
        </p>
      )}

      {card ? (
        <ConfirmationCard
          confirmation={card}
          className="mb-3"
          onUpdated={(updated) => {
            setCard(updated);
            if (updated.status === "executed") {
              setCard(null);
              setMessage("Shared. Your teammates' assistants can now use it.");
              void load();
            } else if (updated.status === "cancelled") {
              setCard(null);
            }
          }}
        />
      ) : gmailConnected === false ? (
        <p className="mb-3 text-xs text-[var(--text-secondary)]">
          To share your emails about this customer,{" "}
          <Link href="/settings/account/connections" className="underline">
            connect Gmail
          </Link>{" "}
          first.
        </p>
      ) : (
        <div className="mb-3 flex flex-wrap items-center gap-2">
          <Button size="sm" variant="outline" disabled={busy} onClick={() => void startShare()}>
            <Mail />
            {busy ? "Reading your emails…" : "Share my emails about this customer"}
          </Button>
          <select
            aria-label="How far back"
            className="h-8 rounded-md border border-[var(--border-default)] bg-transparent px-2 text-xs text-[var(--text-primary)]"
            value={days}
            onChange={(e) => setDays(Number(e.target.value))}
            disabled={busy}
          >
            <option value={14}>last 2 weeks</option>
            <option value={30}>last 30 days</option>
            <option value={90}>last 90 days</option>
          </select>
        </div>
      )}

      {loaded && items.length === 0 ? (
        <p className="text-xs text-[var(--text-secondary)]">Nothing shared yet.</p>
      ) : (
        <ul className="space-y-3">
          {visible.map((item) => (
            <li key={item.id} className="text-sm">
              <div className="flex items-start gap-2">
                <div className="min-w-0 flex-1">
                  <p className="text-xs text-[var(--text-tertiary)]">
                    {new Date(item.occurred_at).toLocaleDateString()}
                    {item.counterpart ? ` · ${item.counterpart}` : ""}
                    {` · shared by ${item.is_mine ? "you" : (item.author_name ?? "a teammate")}`}
                  </p>
                  <p className="text-[var(--text-primary)]">{item.summary}</p>
                </div>
                {(item.is_mine || isOwner) && (
                  <Button
                    variant="ghost"
                    size="icon-xs"
                    aria-label="Remove this item from the project"
                    onClick={() => void remove(item.id)}
                  >
                    <Trash2 />
                  </Button>
                )}
              </div>
            </li>
          ))}
        </ul>
      )}
      {items.length > COLLAPSED_COUNT && (
        <button
          type="button"
          className="mt-3 text-xs text-[var(--text-secondary)] underline"
          onClick={() => setShowAll((v) => !v)}
        >
          {showAll ? "Show fewer" : `Show all ${items.length}`}
        </button>
      )}
    </section>
  );
}
