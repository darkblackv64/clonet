"use client";

import type { DeepAgentMessage } from "@/lib/deep-agent-types";
import type { CrmConfirmation } from "@/lib/types";

import { AssistantTextBubble } from "./AssistantTextBubble";
import { ConfirmationCard } from "./ConfirmationCard";
import { SubAgentCard } from "./SubAgentCard";
import { ToolCallBox } from "./ToolCallBox";

export interface AssistantMessageProps {
  message: DeepAgentMessage;
  onConfirmationUpdated: (confirmation: CrmConfirmation) => void;
}

export function AssistantMessage({
  message,
  onConfirmationUpdated,
}: AssistantMessageProps) {
  const { toolCalls, subAgents, confirmations, content } = message;

  return (
    <>
      {toolCalls && toolCalls.length > 0 && (
        <div className="space-y-1 pl-2">
          {toolCalls.map((tc) => (
            <ToolCallBox key={tc.id} toolCall={tc} />
          ))}
        </div>
      )}

      {subAgents && subAgents.length > 0 && (
        <div className="space-y-1 pl-2">
          {subAgents.map((sa) => (
            <SubAgentCard key={sa.id} subAgent={sa} />
          ))}
        </div>
      )}

      {content && <AssistantTextBubble content={content} />}

      {confirmations && confirmations.length > 0 && (
        <div className="space-y-2 pl-2">
          {confirmations.map((confirmation) => (
            <ConfirmationCard
              key={confirmation.id}
              confirmation={confirmation}
              onUpdated={onConfirmationUpdated}
              className="max-w-[90%]"
            />
          ))}
        </div>
      )}
    </>
  );
}
