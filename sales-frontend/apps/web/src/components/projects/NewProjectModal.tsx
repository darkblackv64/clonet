"use client";

import { Loader2, X } from "lucide-react";
import { useEffect, useState } from "react";

import { apiClient } from "@/lib/api-client";
import type { CrmProvider, Deal } from "@/lib/types";

interface NewProjectModalProps {
  open: boolean;
  onClose: () => void;
  onCreated?: (deal: Deal) => void;
}

const CRM_OPTIONS: { value: "" | CrmProvider; label: string }[] = [
  { value: "", label: "None" },
  { value: "hubspot", label: "HubSpot" },
  { value: "salesforce", label: "Salesforce" },
];

export function NewProjectModal({
  open,
  onClose,
  onCreated,
}: NewProjectModalProps) {
  const [name, setName] = useState("");
  const [companyName, setCompanyName] = useState("");
  const [externalCrm, setExternalCrm] = useState<"" | CrmProvider>("");
  const [externalId, setExternalId] = useState("");
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (open) return;
    setName("");
    setCompanyName("");
    setExternalCrm("");
    setExternalId("");
    setError(null);
  }, [open]);

  if (!open) return null;

  const handleSubmit = async (event: React.FormEvent) => {
    event.preventDefault();
    if (isSubmitting) return;
    if (!name.trim()) {
      setError("Project name is required");
      return;
    }
    setIsSubmitting(true);
    setError(null);
    try {
      // data_sources is intentionally omitted -- the backend defaults to
      // every integration the user has connected (see routers/deals.py),
      // so there's nothing to ask for here.
      const deal = await apiClient.deals.create({
        name: name.trim(),
        company_name: companyName.trim() || null,
        external_crm: externalCrm || null,
        external_id: externalId.trim() || null,
      });
      onCreated?.(deal);
      onClose();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to create project");
    } finally {
      setIsSubmitting(false);
    }
  };

  return (
    <div className="fixed inset-0 z-[3000] flex items-center justify-center bg-black/50 p-4">
      <div
        className="absolute inset-0"
        onClick={onClose}
        aria-hidden="true"
      />
      <div
        role="dialog"
        aria-modal="true"
        aria-labelledby="new-project-title"
        className="relative w-full max-w-lg rounded-2xl border border-[var(--border-default)] bg-[var(--bg-primary)] shadow-xl"
      >
        <header className="flex items-center justify-between px-5 py-4 border-b border-[var(--border-default)]">
          <h2
            id="new-project-title"
            className="text-base font-semibold text-[var(--text-primary)]"
          >
            New project
          </h2>
          <button
            type="button"
            onClick={onClose}
            className="p-1 rounded-md hover:bg-[var(--bg-hover)] text-[var(--text-secondary)]"
            aria-label="Close"
          >
            <X size={16} />
          </button>
        </header>

        <form onSubmit={handleSubmit} className="p-5 space-y-4">
          <div>
            <label className="block text-xs font-medium text-[var(--text-secondary)] mb-1">
              Project name *
            </label>
            <input
              type="text"
              value={name}
              onChange={(event) => setName(event.target.value)}
              placeholder="Acme Q2 expansion"
              className="w-full px-3 py-2 rounded-md border border-[var(--border-default)] bg-[var(--bg-secondary)] text-sm text-[var(--text-primary)] focus:outline-none focus:ring-2 focus:ring-[var(--accent-primary)]"
              required
              maxLength={200}
              autoFocus
            />
          </div>

          <div>
            <label className="block text-xs font-medium text-[var(--text-secondary)] mb-1">
              Company
            </label>
            <input
              type="text"
              value={companyName}
              onChange={(event) => setCompanyName(event.target.value)}
              placeholder="Acme Inc."
              className="w-full px-3 py-2 rounded-md border border-[var(--border-default)] bg-[var(--bg-secondary)] text-sm text-[var(--text-primary)] focus:outline-none focus:ring-2 focus:ring-[var(--accent-primary)]"
              maxLength={200}
            />
          </div>

          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="block text-xs font-medium text-[var(--text-secondary)] mb-1">
                External CRM
              </label>
              <select
                value={externalCrm}
                onChange={(event) =>
                  setExternalCrm(event.target.value as "" | CrmProvider)
                }
                className="w-full px-3 py-2 rounded-md border border-[var(--border-default)] bg-[var(--bg-secondary)] text-sm text-[var(--text-primary)]"
              >
                {CRM_OPTIONS.map((opt) => (
                  <option key={opt.value} value={opt.value}>
                    {opt.label}
                  </option>
                ))}
              </select>
            </div>
            <div>
              <label className="block text-xs font-medium text-[var(--text-secondary)] mb-1">
                External ID
              </label>
              <input
                type="text"
                value={externalId}
                onChange={(event) => setExternalId(event.target.value)}
                placeholder="Optional CRM id"
                className="w-full px-3 py-2 rounded-md border border-[var(--border-default)] bg-[var(--bg-secondary)] text-sm text-[var(--text-primary)] focus:outline-none focus:ring-2 focus:ring-[var(--accent-primary)]"
                maxLength={200}
              />
            </div>
          </div>

          {error && (
            <div className="text-xs text-red-600 bg-red-50 border border-red-200 rounded-md p-2 dark:text-red-300 dark:bg-red-950/40 dark:border-red-900">
              {error}
            </div>
          )}

          <footer className="flex items-center justify-end gap-2 pt-2">
            <button
              type="button"
              onClick={onClose}
              className="px-3 py-2 text-xs rounded-md text-[var(--text-secondary)] hover:bg-[var(--bg-hover)]"
            >
              Cancel
            </button>
            <button
              type="submit"
              disabled={isSubmitting}
              className="flex items-center gap-2 px-4 py-2 text-xs font-medium rounded-md bg-[var(--accent-primary)] text-white hover:opacity-90 disabled:opacity-60"
            >
              {isSubmitting && <Loader2 size={12} className="animate-spin" />}
              Create project
            </button>
          </footer>
        </form>
      </div>
    </div>
  );
}
