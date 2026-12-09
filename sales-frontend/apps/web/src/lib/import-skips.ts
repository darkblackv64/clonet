import type { LeadImportSkip } from "@/lib/types";

export interface SkipGroup {
  reason: string;
  count: number;
  /** First few spreadsheet row numbers, so the user can find them in the file. */
  rows: number[];
}

/**
 * Group skipped CSV rows by why they were skipped, most common first.
 * `rows` is capped so a 5,000-row file doesn't render a wall of numbers.
 */
export function groupSkips(skipped: LeadImportSkip[], maxRows = 5): SkipGroup[] {
  const groups = new Map<string, SkipGroup>();
  for (const skip of skipped) {
    const group = groups.get(skip.reason) ?? { reason: skip.reason, count: 0, rows: [] };
    group.count += 1;
    if (group.rows.length < maxRows) group.rows.push(skip.row_number);
    groups.set(skip.reason, group);
  }
  return [...groups.values()].sort((a, b) => b.count - a.count);
}
