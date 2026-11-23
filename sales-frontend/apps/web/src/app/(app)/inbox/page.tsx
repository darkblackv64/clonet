"use client";

import { useEffect, useMemo, useState } from "react";

import {
  InboxEmptyState,
  InboxFilters,
  InboxHeader,
  InboxItem,
  PausedLeadsPanel,
  type InboxFilterId,
  type InboxFilterOption,
} from "@/components/inbox";
import { MainContent } from "@/components/layout";
import { ErrorBanner } from "@/components/ui/ErrorBanner";
import { SkeletonList } from "@/components/ui/skeleton";
import { apiClient } from "@/lib/api-client";
import type { CrmConfirmation } from "@/lib/types";

const FILTERS: readonly InboxFilterOption[] = [
  { id: "pending", label: "Pending" },
  { id: "executed", label: "Executed" },
  { id: "failed", label: "Failed" },
  { id: "cancelled", label: "Cancelled" },
  { id: "all", label: "All" },
];

const PAGE_SIZE = 100;

export default function InboxPage() {
  const [confirmations, setConfirmations] = useState<CrmConfirmation[]>([]);
  const [filter, setFilter] = useState<InboxFilterId>("pending");
  const [isLoading, setIsLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    const load = async () => {
      setIsLoading(true);
      setError(null);
      try {
        const rows = await apiClient.crmConfirmations.list({
          status: filter === "all" ? undefined : filter,
          limit: PAGE_SIZE,
        });
        if (cancelled) return;
        setConfirmations(rows);
      } catch (err) {
        if (cancelled) return;
        setError(err instanceof Error ? err.message : "Failed to load inbox");
      } finally {
        if (!cancelled) setIsLoading(false);
      }
    };
    void load();
    return () => {
      cancelled = true;
    };
  }, [filter]);

  const pendingCount = useMemo(
    () => confirmations.filter((row) => row.status === "pending").length,
    [confirmations]
  );

  const handleUpdated = (updated: CrmConfirmation) => {
    setConfirmations((prev) =>
      prev.map((row) => (row.id === updated.id ? updated : row))
    );
  };

  return (
    <MainContent className="pt-8">
      <InboxHeader
        pendingCount={pendingCount}
        showPendingBadge={filter === "pending"}
      />

      <PausedLeadsPanel />

      <InboxFilters
        options={FILTERS}
        value={filter}
        onChange={setFilter}
      />

      {error && <ErrorBanner message={error} className="mb-4" />}

      {isLoading ? (
        <SkeletonList rows={4} />
      ) : confirmations.length === 0 ? (
        <InboxEmptyState />
      ) : (
        <ul className="space-y-3">
          {confirmations.map((row) => (
            <InboxItem
              key={row.id}
              confirmation={row}
              onUpdated={handleUpdated}
            />
          ))}
        </ul>
      )}
    </MainContent>
  );
}
