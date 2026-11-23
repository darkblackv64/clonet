"use client";

import { forwardRef } from "react";

import type { DeepAgentMessage, SubAgent, ToolCall } from "@/lib/deep-agent-types";
import type { CrmConfirmation } from "@/lib/types";

import { AssistantMessage } from "./AssistantMessage";
import { LiveAgentActivity } from "./LiveAgentActivity";
import { UserMessageBubble } from "./UserMessageBubble";

export interface MessageAuthors {
  /** The signed-in user's id, so their own messages read "You". */
  myUserId: string | null;
  /** user_id -> display name for teammates in a shared project chat. */
  names: Record<string, string>;
}

function authorLabelFor(
  message: DeepAgentMessage,
  authors: MessageAuthors | undefined
): string {
  const author = message.author_user_id;
  if (!author || !authors || author === authors.myUserId) return "You";
  return authors.names[author] ?? "Teammate";
}

export interface MessageListProps {
  authors?: MessageAuthors;
  messages: DeepAgentMessage[];
  isLoading: boolean;
  streamingContent: string;
  activeToolCalls: ToolCall[];
  activeSubAgents: SubAgent[];
  onConfirmationUpdated: (confirmation: CrmConfirmation) => void;
}

export const MessageList = forwardRef<HTMLDivElement, MessageListProps>(
  function MessageList(
    {
      authors,
      messages,
      isLoading,
      streamingContent,
      activeToolCalls,
      activeSubAgents,
      onConfirmationUpdated,
    },
    endRef
  ) {
    return (
      <div className="flex-1 overflow-y-auto">
        <div className="mx-auto w-full max-w-5xl space-y-4 p-4">
          {messages.map((msg) => (
            <div key={msg.id} className="space-y-2">
              {msg.role === "user" && (
                <UserMessageBubble
                  content={msg.content}
                  authorLabel={authorLabelFor(msg, authors)}
                />
              )}
              {msg.role === "assistant" && (
                <AssistantMessage
                  message={msg}
                  onConfirmationUpdated={onConfirmationUpdated}
                />
              )}
            </div>
          ))}

          {isLoading && (
            <LiveAgentActivity
              streamingContent={streamingContent}
              activeToolCalls={activeToolCalls}
              activeSubAgents={activeSubAgents}
            />
          )}

          <div ref={endRef} />
        </div>
      </div>
    );
  }
);
