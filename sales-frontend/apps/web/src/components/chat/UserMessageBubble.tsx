"use client";

export interface UserMessageBubbleProps {
  content: string;
  /** Who wrote it. Defaults to "You"; a teammate's name in a shared chat. */
  authorLabel?: string;
}

export function UserMessageBubble({
  content,
  authorLabel = "You",
}: UserMessageBubbleProps) {
  return (
    <div className="flex flex-col items-end gap-1 pr-2">
      <span className="text-[10px] font-semibold uppercase tracking-wider text-[var(--accent-primary)]">
        {authorLabel}
      </span>
      <p className="max-w-[85%] text-right text-sm text-[var(--text-primary)] whitespace-pre-wrap leading-relaxed">
        {content}
      </p>
    </div>
  );
}
