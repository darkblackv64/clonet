"use client";

import { Loader2, Upload } from "lucide-react";
import { useRef, useState } from "react";

import { apiClient } from "@/lib/api-client";
import type { LeadImportResult } from "@/lib/types";

export interface CsvImportButtonProps {
  onImported: (result: LeadImportResult) => void;
}

export function CsvImportButton({ onImported }: CsvImportButtonProps) {
  const inputRef = useRef<HTMLInputElement>(null);
  const [isUploading, setIsUploading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function handleChange(event: React.ChangeEvent<HTMLInputElement>) {
    const file = event.target.files?.[0];
    event.target.value = "";
    if (!file) return;
    setIsUploading(true);
    setError(null);
    try {
      const result = await apiClient.leads.import(file);
      onImported(result);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Import failed");
    } finally {
      setIsUploading(false);
    }
  }

  return (
    <div className="flex flex-col items-end gap-1">
      <button
        type="button"
        onClick={() => inputRef.current?.click()}
        disabled={isUploading}
        className="flex items-center gap-2 px-3 py-2 text-sm font-medium rounded-md bg-[var(--accent-primary)] text-white hover:opacity-90 disabled:cursor-not-allowed disabled:opacity-50"
      >
        {isUploading ? (
          <Loader2 size={14} className="animate-spin" />
        ) : (
          <Upload size={14} />
        )}
        Import backlog CSV
      </button>
      <input
        ref={inputRef}
        type="file"
        accept=".csv,text/csv"
        className="hidden"
        onChange={handleChange}
      />
      {error && <p className="text-xs text-red-400">{error}</p>}
    </div>
  );
}
