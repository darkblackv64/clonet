"use client";

import { Building2, Clock, Plus, Search } from "lucide-react";
import Link from "next/link";
import { useEffect, useState } from "react";

import { MainContent } from "@/components/layout";
import { NewProjectModal } from "@/components/projects";
import { Button } from "@/components/ui/button";
import { ErrorBanner } from "@/components/ui/ErrorBanner";
import { SkeletonCard } from "@/components/ui/skeleton";
import { apiClient } from "@/lib/api-client";
import type { Deal } from "@/lib/types";
import { cn } from "@/lib/utils";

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

// Mirrors services.deal_staleness.STALE_THRESHOLD_DAYS on the backend --
// the point this flag turns on should match when the proactive Slack
// nudge would fire, so the list and the DM agree on what "quiet" means.
const STALE_THRESHOLD_HOURS = 7 * 24;

function isStale(iso: string | null): boolean {
  if (!iso) return false;
  const hours = (Date.now() - new Date(iso).getTime()) / 3_600_000;
  return hours >= STALE_THRESHOLD_HOURS;
}

type View = "all" | "mine" | "following" | "quiet";

const PAGE_SIZE = 30;
const SEARCH_DEBOUNCE_MS = 250;
const NO_COUNTS = { all: 0, mine: 0, following: 0, quiet: 0 };

export default function ProjectsPage() {
  const [deals, setDeals] = useState<Deal[]>([]);
  const [total, setTotal] = useState(0);
  const [counts, setCounts] = useState(NO_COUNTS);
  const [view, setView] = useState<View>("all");
  const [sortQuietFirst, setSortQuietFirst] = useState(false);
  // user_id -> display name, so cards can say who owns a shared project.
  const [names, setNames] = useState<Record<string, string>>({});
  const [isLoading, setIsLoading] = useState(true);
  const [isLoadingMore, setIsLoadingMore] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [search, setSearch] = useState("");
  const [query, setQuery] = useState("");
  const [modalOpen, setModalOpen] = useState(false);
  const [reloadKey, setReloadKey] = useState(0);

  // Wait for a pause in typing before asking the server.
  useEffect(() => {
    const t = setTimeout(() => setQuery(search.trim()), SEARCH_DEBOUNCE_MS);
    return () => clearTimeout(t);
  }, [search]);

  // Search, filter and sort are done by the server, so this works with any number of
  // projects. Changing any of them starts again from the first page.
  useEffect(() => {
    let cancelled = false;
    const load = async () => {
      setIsLoading(true);
      setError(null);
      try {
        const page = await apiClient.deals.page({
          q: query || undefined,
          view,
          sort: sortQuietFirst ? "quiet" : "recent",
          limit: PAGE_SIZE,
          offset: 0,
        });
        if (cancelled) return;
        setDeals(page.items);
        setTotal(page.total);
        setCounts(page.counts);
      } catch (err) {
        if (cancelled) return;
        setError(err instanceof Error ? err.message : "Failed to load projects");
      } finally {
        if (!cancelled) setIsLoading(false);
      }
    };
    void load();
    return () => {
      cancelled = true;
    };
  }, [query, view, sortQuietFirst, reloadKey]);

  const loadMore = async () => {
    setIsLoadingMore(true);
    try {
      const page = await apiClient.deals.page({
        q: query || undefined,
        view,
        sort: sortQuietFirst ? "quiet" : "recent",
        limit: PAGE_SIZE,
        offset: deals.length,
      });
      setDeals((prev) => [...prev, ...page.items]);
      setTotal(page.total);
      setCounts(page.counts);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load more projects");
    } finally {
      setIsLoadingMore(false);
    }
  };

  useEffect(() => {
    // Best-effort: without names the cards simply omit the owner.
    apiClient.org
      .get()
      .then((org) =>
        setNames(
          Object.fromEntries(
            org.members.map((m) => [
              m.user_id,
              m.is_me ? "you" : m.email ? m.email.split("@")[0] : "a teammate",
            ])
          )
        )
      )
      .catch(() => undefined);
  }, []);

  const filtered = deals;

  return (
    <MainContent className="pt-10">
      <div className="flex items-center justify-between mb-6">
        <div>
          <h1 className="text-2xl font-semibold text-[var(--text-primary)]">
            Projects
          </h1>
          <p className="text-sm text-[var(--text-tertiary)] mt-1">
            One project = one deal. Chats and memory are scoped to each project.
          </p>
        </div>
        <Button onClick={() => setModalOpen(true)}>
          <Plus size={14} />
          New project
        </Button>
      </div>

      <div className="relative mb-4">
        <Search
          size={14}
          className="absolute left-3 top-1/2 -translate-y-1/2 text-[var(--text-tertiary)]"
        />
        <input
          type="text"
          value={search}
          onChange={(event) => setSearch(event.target.value)}
          placeholder="Search by project or company name…"
          className="w-full pl-9 pr-3 py-2 text-sm rounded-md border border-[var(--border-default)] bg-[var(--bg-secondary)] text-[var(--text-primary)] focus:outline-none focus:ring-2 focus:ring-[var(--accent-primary)]"
        />
      </div>

      {counts.all > 0 && (
        <div className="mb-4 flex flex-wrap items-center gap-2">
          {(
            [
              ["all", "All"],
              ["mine", "Mine"],
              ["following", "Following"],
              ["quiet", "Gone quiet"],
            ] as const
          )
            .filter(([key]) => key === "all" || key === "quiet" || counts.following > 0)
            .map(([key, label]) => (
              <button
                key={key}
                type="button"
                onClick={() => setView(key)}
                aria-pressed={view === key}
                className={cn(
                  "rounded-full border px-3 py-1 text-xs",
                  view === key
                    ? "border-[var(--accent-primary)] bg-[var(--bg-tertiary)] text-[var(--text-primary)]"
                    : "border-[var(--border-default)] text-[var(--text-secondary)] hover:bg-[var(--bg-tertiary)]"
                )}
              >
                {label} · {counts[key]}
              </button>
            ))}
          <label className="ml-auto flex items-center gap-2 text-xs text-[var(--text-secondary)]">
            <input
              type="checkbox"
              checked={sortQuietFirst}
              onChange={(e) => setSortQuietFirst(e.target.checked)}
            />
            Longest quiet first
          </label>
        </div>
      )}

      {error && <ErrorBanner message={error} className="mb-4" />}

      {isLoading ? (
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-3">
          {Array.from({ length: 6 }).map((_, index) => (
            <SkeletonCard key={index} />
          ))}
        </div>
      ) : filtered.length === 0 ? (
        <div className="text-center py-16 border border-dashed border-[var(--border-default)] rounded-xl">
          <Building2
            size={32}
            className="mx-auto mb-3 text-[var(--text-tertiary)]"
          />
          <p className="text-sm text-[var(--text-secondary)] mb-3">
            {counts.all === 0
              ? "No projects yet."
              : "No projects match your search or filter."}
          </p>
          {counts.all === 0 && (
            <Button onClick={() => setModalOpen(true)}>
              <Plus size={14} />
              Create your first project
            </Button>
          )}
        </div>
      ) : (
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-3">
          {filtered.map((deal) => {
            const stale = isStale(deal.last_contacted_at);
            return (
            <Link
              key={deal.id}
              href={`/projects/${deal.id}`}
              className={cn(
                "block p-4 rounded-xl border bg-[var(--bg-secondary)]",
                "hover:shadow-sm transition-all",
                stale
                  ? "border-amber-400/50 hover:border-amber-500"
                  : "border-[var(--border-default)] hover:border-[var(--accent-primary)]"
              )}
            >
              <div className="flex items-start justify-between mb-2">
                <h3 className="text-sm font-semibold text-[var(--text-primary)] line-clamp-1">
                  {deal.name}
                </h3>
                {deal.external_crm && (
                  <span className="text-[10px] px-1.5 py-0.5 rounded bg-[var(--bg-tertiary)] text-[var(--text-secondary)] uppercase tracking-wider">
                    {deal.external_crm}
                  </span>
                )}
              </div>
              {deal.company_name && (
                <p className="text-xs text-[var(--text-secondary)] mb-3 flex items-center gap-1">
                  <Building2 size={11} />
                  {deal.company_name}
                </p>
              )}
              {(deal.member_count ?? 1) > 1 && (
                <p className="mb-1 text-[11px] text-[var(--text-secondary)]">
                  {deal.my_role === "collaborator"
                    ? `Following · owner ${names[deal.owner_user_id ?? ""] ?? "a teammate"}`
                    : `${deal.member_count} people on this`}
                </p>
              )}
              <div
                className={cn(
                  "flex items-center gap-1 text-[11px]",
                  stale ? "text-amber-600 dark:text-amber-400 font-medium" : "text-[var(--text-tertiary)]"
                )}
              >
                <Clock size={11} />
                Last contact · {relativeTime(deal.last_contacted_at)}
                {stale && " — gone quiet"}
              </div>
              {deal.data_sources.length > 0 && (
                <div className="flex flex-wrap gap-1 mt-2">
                  {deal.data_sources.map((source) => (
                    <span
                      key={source}
                      className="text-[10px] px-1.5 py-0.5 rounded-full bg-[var(--bg-tertiary)] text-[var(--text-secondary)]"
                    >
                      {source}
                    </span>
                  ))}
                </div>
              )}
            </Link>
            );
          })}
        </div>
      )}

      {!isLoading && deals.length < total && (
        <div className="mt-4 flex flex-col items-center gap-1">
          <Button variant="outline" onClick={() => void loadMore()} disabled={isLoadingMore}>
            {isLoadingMore ? "Loading…" : "Show more"}
          </Button>
          <p className="text-xs text-[var(--text-secondary)]">
            Showing {deals.length} of {total}
          </p>
        </div>
      )}

      <NewProjectModal
        open={modalOpen}
        onClose={() => setModalOpen(false)}
        onCreated={() => setReloadKey((k) => k + 1)}
      />
    </MainContent>
  );
}
