"use client";

import {
  AlertTriangle,
  Brain,
  CheckCircle2,
  Loader2,
  Pencil,
  RefreshCw,
} from "lucide-react";
import { useState } from "react";

import { apiClient } from "@/lib/api-client";
import { IntegrationIcon } from "@/components/sales-assistant/IntegrationIcon";
import type { DataSource, Deal, DealMemory } from "@/lib/types";
import { cn } from "@/lib/utils";

interface ProjectMemoryPanelProps {
  deal: Deal;
  onRefreshed?: (memory: DealMemory) => void;
  className?: string;
}

const MEMORY_STALE_HOURS = 24;

function relativeTime(iso: string | null): string {
  if (!iso) return "never updated";
  const updated = new Date(iso).getTime();
  const diffMs = Date.now() - updated;
  const minutes = Math.round(diffMs / 60_000);
  if (minutes < 1) return "just now";
  if (minutes < 60) return `${minutes}m ago`;
  const hours = Math.round(minutes / 60);
  if (hours < 24) return `${hours}h ago`;
  const days = Math.round(hours / 24);
  return `${days}d ago`;
}

function isStale(iso: string | null): boolean {
  if (!iso) return true;
  const ageHours = (Date.now() - new Date(iso).getTime()) / 3_600_000;
  return ageHours > MEMORY_STALE_HOURS;
}

function formatSourceKey(key: string): string {
  if (!key) return key;
  return key.charAt(0).toUpperCase() + key.slice(1);
}

interface ClosedOutcomeItem {
  source: "hubspot" | "salesforce";
  name: string;
  stageLabel: string | null;
  isWon: boolean | null;
}

/** Scans the already-fetched memory for any HubSpot deal / Salesforce
 * opportunity already marked closed -- the whole point being to catch
 * "we wanted to close this" vs. "the CRM already shows it closed" without
 * the user having to read raw stage strings. See services/deal_memory.py
 * and integrations/{hubspot,salesforce}/service.py on the backend for
 * where is_closed/is_won/stage_label get computed. */
function findClosedOutcomes(
  memory: Record<string, unknown> | null
): ClosedOutcomeItem[] {
  if (!memory) return [];
  const items: ClosedOutcomeItem[] = [];
  // A company usually has history (old deals won or lost) next to a live one. The banner
  // says "this project already closed in the CRM", which is only true when NOTHING is open.
  const hubspotDeals = ((memory.hubspot as { deals?: Record<string, unknown>[] } | undefined)?.deals ?? []);
  const sfOpps = ((memory.salesforce as { opportunities?: Record<string, unknown>[] } | undefined)?.opportunities ?? []);
  if ([...hubspotDeals, ...sfOpps].some((d) => d.is_closed !== true)) return [];

  const hubspot = memory.hubspot as { deals?: unknown[] } | undefined;
  for (const raw of hubspot?.deals ?? []) {
    const deal = raw as Record<string, unknown>;
    if (deal.is_closed === true) {
      items.push({
        source: "hubspot",
        name: String(deal.name ?? "Untitled deal"),
        stageLabel: (deal.stage_label as string | null) ?? null,
        isWon: (deal.is_won as boolean | null) ?? null,
      });
    }
  }

  const salesforce = memory.salesforce as { opportunities?: unknown[] } | undefined;
  for (const raw of salesforce?.opportunities ?? []) {
    const opp = raw as Record<string, unknown>;
    if (opp.is_closed === true) {
      items.push({
        source: "salesforce",
        name: String(opp.name ?? "Untitled opportunity"),
        stageLabel: (opp.stage_name as string | null) ?? null,
        isWon: (opp.is_won as boolean | null) ?? null,
      });
    }
  }

  return items;
}

function summarizeSection(section: unknown): string {
  if (section === null || section === undefined) return "No data available";
  if (typeof section === "string") return section;
  if (Array.isArray(section)) {
    return section.length === 0
      ? "No items"
      : `${section.length} item${section.length === 1 ? "" : "s"}`;
  }
  if (typeof section === "object") {
    const entries = Object.entries(section as Record<string, unknown>);
    if (entries.length === 0) return "Empty";
    return entries
      .slice(0, 4)
      .map(([k, v]) => {
        if (Array.isArray(v)) return `${k}: ${v.length}`;
        if (typeof v === "object" && v !== null) return `${k}: …`;
        return `${k}: ${String(v)}`;
      })
      .join(" · ");
  }
  return String(section);
}

export function ProjectMemoryPanel({
  deal,
  onRefreshed,
  className,
}: ProjectMemoryPanelProps) {
  const [memory, setMemory] = useState<Record<string, unknown> | null>(
    deal.memory
  );
  const [updatedAt, setUpdatedAt] = useState<string | null>(
    deal.memory_updated_at
  );
  const [isRefreshing, setIsRefreshing] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [dataSources, setDataSources] = useState<string[]>(deal.data_sources);
  const [isEditingSources, setIsEditingSources] = useState(false);
  const [availableSources, setAvailableSources] = useState<DataSource[]>([]);
  const [selectedSources, setSelectedSources] = useState<Set<DataSource>>(
    new Set()
  );
  const [isLoadingSources, setIsLoadingSources] = useState(false);
  const [isSavingSources, setIsSavingSources] = useState(false);
  const [warnings, setWarnings] = useState<string[]>([]);

  const stale = isStale(updatedAt);
  const entries = memory ? Object.entries(memory) : [];
  const closedOutcomes = findClosedOutcomes(memory);

  const handleRefresh = async () => {
    if (isRefreshing) return;
    setIsRefreshing(true);
    setError(null);
    setWarnings([]);
    try {
      const refreshed = await apiClient.deals.refreshMemory(deal.id);
      setMemory(refreshed.memory);
      setUpdatedAt(refreshed.memory_updated_at);
      setDataSources(refreshed.data_sources);
      setWarnings(refreshed.warnings ?? []);
      onRefreshed?.(refreshed);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Unknown error");
    } finally {
      setIsRefreshing(false);
    }
  };

  const openEditSources = async () => {
    setIsEditingSources(true);
    setError(null);
    setSelectedSources(new Set(dataSources as DataSource[]));
    setIsLoadingSources(true);
    try {
      const sources = await apiClient.deals.availableSources();
      setAvailableSources(sources);
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Failed to load available sources"
      );
    } finally {
      setIsLoadingSources(false);
    }
  };

  const toggleSource = (source: DataSource) => {
    setSelectedSources((prev) => {
      const next = new Set(prev);
      if (next.has(source)) {
        next.delete(source);
      } else {
        next.add(source);
      }
      return next;
    });
  };

  const handleSaveSources = async () => {
    if (isSavingSources) return;
    setIsSavingSources(true);
    setError(null);
    try {
      const updated = await apiClient.deals.update(deal.id, {
        data_sources: Array.from(selectedSources),
      });
      setDataSources(updated.data_sources);
      setIsEditingSources(false);
      // Saving new sources with stale/empty memory is a dead end on its
      // own -- the panel would still show "No memory yet" until a
      // separate manual Refresh click. Chaining one here means picking
      // sources and seeing real data is a single action, not two.
      await handleRefresh();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to save data sources");
    } finally {
      setIsSavingSources(false);
    }
  };

  return (
    <section
      className={cn(
        "rounded-xl border border-[var(--border-default)] bg-[var(--bg-secondary)]",
        className
      )}
    >
      <header className="flex items-center justify-between px-4 py-3.5 border-b border-[var(--border-default)] bg-gradient-to-r from-[var(--accent-primary)]/[0.06] to-transparent rounded-t-xl">
        <div className="flex items-center gap-2.5">
          <div className="flex items-center justify-center w-7 h-7 rounded-lg bg-[var(--accent-primary)]/15">
            <Brain size={15} className="text-[var(--accent-primary)]" />
          </div>
          <div className="flex flex-col leading-tight">
            <h3 className="text-sm font-semibold text-[var(--text-primary)]">
              Project memory
            </h3>
            <span className="text-[11px] text-[var(--text-tertiary)]">
              Updated {relativeTime(updatedAt)}
            </span>
          </div>
        </div>
        <button
          type="button"
          onClick={handleRefresh}
          disabled={isRefreshing}
          className={cn(
            "flex items-center gap-1.5 text-xs font-medium px-2.5 py-1.5 rounded-md",
            "border border-[var(--border-default)] bg-[var(--bg-primary)] text-[var(--text-secondary)]",
            "hover:bg-[var(--accent-primary)]/10 hover:border-[var(--accent-primary)]/40 hover:text-[var(--accent-primary)]",
            "transition-colors disabled:opacity-60 disabled:cursor-not-allowed"
          )}
        >
          <RefreshCw
            size={12}
            className={cn(isRefreshing && "animate-spin")}
          />
          {isRefreshing ? "Refreshing…" : "Refresh"}
        </button>
      </header>

      {closedOutcomes.length > 0 && (
        <div className="flex flex-col gap-1.5 px-4 py-2.5 text-xs text-emerald-800 bg-emerald-50 border-b border-emerald-200 dark:text-emerald-300 dark:bg-emerald-950/40 dark:border-emerald-900">
          <div className="flex items-center gap-2 font-medium">
            <CheckCircle2 size={14} />
            <span>
              Already closed in the CRM — double-check this project still
              needs work:
            </span>
          </div>
          <ul className="pl-5 list-disc space-y-0.5">
            {closedOutcomes.map((item, i) => (
              <li key={`${item.source}-${i}`}>
                {item.name}
                {item.stageLabel ? ` — ${item.stageLabel}` : ""}
                {item.isWon === true && " (Won)"}
                {item.isWon === false && " (Lost)"}
                {" · "}
                {formatSourceKey(item.source)}
              </li>
            ))}
          </ul>
        </div>
      )}

      {stale && (
        <div className="flex items-center gap-2 px-4 py-2 text-xs text-amber-700 bg-amber-50 border-b border-amber-200 dark:text-amber-300 dark:bg-amber-950/40 dark:border-amber-900">
          <AlertTriangle size={14} />
          <span>
            Memory is stale — refresh to pull the latest data from the selected
            sources.
          </span>
        </div>
      )}

      {warnings.length > 0 && (
        <div className="px-4 py-2 text-xs text-amber-700 bg-amber-50 border-b border-amber-200 dark:text-amber-300 dark:bg-amber-950/40 dark:border-amber-900">
          {warnings.map((w) => (
            <p key={w}>{w}</p>
          ))}
        </div>
      )}

      {error && (
        <div className="px-4 py-2 text-xs text-red-600 bg-red-50 border-b border-red-200 dark:text-red-300 dark:bg-red-950/40 dark:border-red-900">
          Failed to refresh: {error}
        </div>
      )}

      <div className="p-4 space-y-2.5">
        {entries.length === 0 ? (
          <div className="flex flex-col items-center text-center gap-2 py-8 px-2">
            <div className="flex items-center justify-center w-10 h-10 rounded-full bg-[var(--bg-tertiary)]">
              <Brain size={18} className="text-[var(--text-tertiary)]" />
            </div>
            <p className="text-sm text-[var(--text-tertiary)] max-w-[220px]">
              {dataSources.length === 0
                ? "No data sources configured yet — pick at least one below, then Refresh."
                : "No memory yet. Send the first message in a deal chat or click Refresh to build it."}
            </p>
          </div>
        ) : (
          entries.map(([source, payload]) => (
            <div
              key={source}
              className="rounded-lg border border-[var(--border-default)] bg-[var(--bg-primary)] p-3 hover:border-[var(--accent-primary)]/30 transition-colors"
            >
              <div className="flex items-center gap-2 mb-1.5">
                <IntegrationIcon name={source} size={14} />
                <span className="text-xs font-semibold uppercase tracking-wider text-[var(--text-secondary)]">
                  {formatSourceKey(source)}
                </span>
              </div>
              <p className="text-xs text-[var(--text-secondary)] leading-relaxed">
                {summarizeSection(payload)}
              </p>
            </div>
          ))
        )}
      </div>

      <footer className="px-4 py-3 border-t border-[var(--border-default)]">
        {isEditingSources ? (
          <div className="space-y-2">
            <span className="text-xs text-[var(--text-tertiary)]">
              Data sources
            </span>
            {isLoadingSources ? (
              <div className="flex items-center gap-2 text-xs text-[var(--text-tertiary)]">
                <Loader2 size={12} className="animate-spin" /> Loading…
              </div>
            ) : availableSources.length === 0 ? (
              <p className="text-xs text-[var(--text-tertiary)]">
                No integrations connected. Go to Settings to connect one.
              </p>
            ) : (
              <div className="flex flex-wrap gap-2">
                {availableSources.map((source) => {
                  const checked = selectedSources.has(source);
                  return (
                    <label
                      key={source}
                      className={cn(
                        "flex items-center gap-2 px-3 py-1.5 rounded-full border cursor-pointer text-xs font-medium transition-colors",
                        checked
                          ? "border-[var(--accent-primary)] bg-[var(--accent-primary)]/10 text-[var(--accent-primary)]"
                          : "border-[var(--border-default)] bg-[var(--bg-primary)] text-[var(--text-secondary)] hover:border-[var(--text-tertiary)]"
                      )}
                    >
                      <input
                        type="checkbox"
                        className="sr-only"
                        checked={checked}
                        onChange={() => toggleSource(source)}
                      />
                      <IntegrationIcon name={source} size={14} />
                      {formatSourceKey(source)}
                    </label>
                  );
                })}
              </div>
            )}
            <div className="flex items-center justify-end gap-2 pt-1">
              <button
                type="button"
                onClick={() => setIsEditingSources(false)}
                className="px-2.5 py-1 text-xs rounded-md text-[var(--text-secondary)] hover:bg-[var(--bg-hover)]"
              >
                Cancel
              </button>
              <button
                type="button"
                onClick={handleSaveSources}
                disabled={isSavingSources}
                className="flex items-center gap-1.5 px-2.5 py-1 text-xs font-medium rounded-md bg-[var(--accent-primary)] text-white hover:opacity-90 disabled:opacity-60"
              >
                {isSavingSources && (
                  <Loader2 size={12} className="animate-spin" />
                )}
                Save & refresh
              </button>
            </div>
          </div>
        ) : (
          <div className="flex flex-wrap items-center gap-1.5">
            <span className="text-xs text-[var(--text-tertiary)]">
              Sources:
            </span>
            {dataSources.length === 0 ? (
              <span className="text-xs text-[var(--text-tertiary)] italic">
                none configured
              </span>
            ) : (
              dataSources.map((source) => (
                <span
                  key={source}
                  className="flex items-center gap-1.5 text-xs font-medium px-2 py-0.5 rounded-full bg-[var(--bg-tertiary)] text-[var(--text-secondary)]"
                >
                  <IntegrationIcon name={source} size={12} />
                  {formatSourceKey(source)}
                </span>
              ))
            )}
            <button
              type="button"
              onClick={openEditSources}
              className="flex items-center gap-1 ml-1 text-xs text-[var(--text-tertiary)] hover:text-[var(--accent-primary)]"
              aria-label="Edit data sources"
            >
              <Pencil size={11} />
              Edit
            </button>
          </div>
        )}
      </footer>
    </section>
  );
}
