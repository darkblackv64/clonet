"use client";

export function InboxEmptyState() {
  return (
    <div className="rounded-xl border border-dashed border-[var(--border-default)] p-8 text-center text-sm text-[var(--text-tertiary)]">
      Nothing here. When the agent wants to write to your CRM, it&apos;ll show
      up in this inbox for your approval.
    </div>
  );
}
