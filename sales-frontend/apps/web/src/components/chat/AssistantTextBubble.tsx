"use client";

import { MarkdownContent } from "./MarkdownContent";

export interface AssistantTextBubbleProps {
  content: string;
  /** Shows a blinking cursor at the end — use while a response is still streaming in. */
  isStreaming?: boolean;
}

/**
 * The assistant's actual reply, rendered inline in the chat column. This
 * used to be hidden behind a non-interactive "Answer in Canvas" teaser card
 * (ResponsePreviewCard) — the real text only ever showed up in the
 * secondary Canvas pane, which broke the basic expectation of a chat.
 */
export function AssistantTextBubble({ content, isStreaming }: AssistantTextBubbleProps) {
  return (
    <div className="flex flex-col items-start gap-1 pl-2">
      <span className="text-[10px] font-semibold uppercase tracking-wider text-[var(--text-tertiary)]">
        Clonett
      </span>
      <div className="max-w-[85%] text-sm text-[var(--text-primary)]">
        <MarkdownContent content={content} />
        {isStreaming && (
          <span
            className="ml-0.5 inline-block h-3.5 w-1.5 animate-pulse bg-[var(--text-tertiary)] align-text-bottom"
            aria-hidden
          />
        )}
      </div>
    </div>
  );
}
