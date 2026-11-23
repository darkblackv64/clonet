"use client";

import { StatusDot } from "./StatusDot";

export interface ChatColumnHeaderProps {
  title: string;
  isLoading: boolean;
  statusText: string;
}

export function ChatColumnHeader({
  title,
  isLoading,
  statusText,
}: ChatColumnHeaderProps) {
  return (
    <div className="border-b border-[var(--border-default)] bg-[var(--bg-primary)]">
      {/* pl-16 (not pl-4) reserves room for the floating sidebar-toggle
          button, which is fixed-positioned over this same top-left corner
          on every page — everywhere else is safe because MainContent
          centers narrower content with enough margin; this view is
          full-bleed and has no such margin by default. mx-auto max-w-5xl
          keeps this aligned with the message list/input below instead of
          spanning the full-bleed bar width. */}
      <div className="mx-auto flex max-w-5xl items-center gap-2 py-3 pl-16 pr-4">
        <h3 className="text-sm font-semibold tracking-tight text-[var(--text-primary)]">
          {title}
        </h3>
        <span className="text-[var(--border-hover)]">·</span>
        <StatusDot tone={isLoading ? "active" : "ready"} label={statusText} />
      </div>
    </div>
  );
}
