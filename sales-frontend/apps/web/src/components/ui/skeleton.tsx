import { cn } from "@/lib/utils";

/**
 * Base pulsing block. Composes into the variants below — use this directly
 * for one-off shapes a page needs that don't fit `SkeletonText`/`SkeletonCard`/
 * `SkeletonTableRow`.
 */
export function Skeleton({ className }: { className?: string }) {
  return (
    <div
      className={cn(
        "animate-pulse rounded-md bg-[var(--bg-tertiary)]",
        className
      )}
    />
  );
}

/** A handful of text-line placeholders, the last one shorter (reads as a paragraph). */
export function SkeletonText({
  lines = 3,
  className,
}: {
  lines?: number;
  className?: string;
}) {
  return (
    <div className={cn("space-y-2", className)}>
      {Array.from({ length: lines }).map((_, index) => (
        <Skeleton
          key={index}
          className={cn(
            "h-3.5",
            index === lines - 1 ? "w-2/3" : "w-full"
          )}
        />
      ))}
    </div>
  );
}

/** A list/grid card placeholder — matches the common "icon/avatar + two lines" row shape. */
export function SkeletonCard({ className }: { className?: string }) {
  return (
    <div
      className={cn(
        "rounded-xl border border-[var(--border-default)] bg-[var(--bg-secondary)] p-4",
        className
      )}
    >
      <div className="flex items-center gap-3">
        <Skeleton className="h-9 w-9 shrink-0 rounded-full" />
        <div className="flex-1 space-y-2">
          <Skeleton className="h-3.5 w-2/5" />
          <Skeleton className="h-3 w-3/5" />
        </div>
      </div>
    </div>
  );
}

/** Several `SkeletonCard`s stacked — the default replacement for a bare "Loading…" list. */
export function SkeletonList({ rows = 5 }: { rows?: number }) {
  return (
    <div className="space-y-3">
      {Array.from({ length: rows }).map((_, index) => (
        <SkeletonCard key={index} />
      ))}
    </div>
  );
}

/** One `<tr>` of placeholder `<td>`s — for tables, so column widths line up with real rows. */
export function SkeletonTableRow({ columns = 4 }: { columns?: number }) {
  return (
    <tr>
      {Array.from({ length: columns }).map((_, index) => (
        <td key={index} className="px-4 py-3">
          <Skeleton className="h-3.5 w-full max-w-[160px]" />
        </td>
      ))}
    </tr>
  );
}
