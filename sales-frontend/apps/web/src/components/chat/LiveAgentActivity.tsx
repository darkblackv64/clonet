"use client";

import type { SubAgent, ToolCall } from "@/lib/deep-agent-types";

import { AssistantTextBubble } from "./AssistantTextBubble";
import { SubAgentCard } from "./SubAgentCard";
import { ThinkingIndicator } from "./ThinkingIndicator";
import { ToolCallBox } from "./ToolCallBox";

export interface LiveAgentActivityProps {
  streamingContent: string;
  activeToolCalls: ToolCall[];
  activeSubAgents: SubAgent[];
}

export function LiveAgentActivity({
  streamingContent,
  activeToolCalls,
  activeSubAgents,
}: LiveAgentActivityProps) {
  const hasActivity =
    activeToolCalls.length > 0 || activeSubAgents.length > 0;

  return (
    <div className="space-y-2">
      {activeSubAgents.length > 0 && (
        <div className="space-y-1 pl-2">
          {activeSubAgents.map((sa) => (
            <SubAgentCard key={sa.id} subAgent={sa} />
          ))}
        </div>
      )}

      {activeToolCalls.length > 0 && (
        <div className="space-y-1 pl-2">
          {activeToolCalls.map((tc) => (
            <ToolCallBox key={tc.id} toolCall={tc} />
          ))}
        </div>
      )}

      {!streamingContent && !hasActivity && <ThinkingIndicator />}

      {streamingContent && (
        <AssistantTextBubble content={streamingContent} isStreaming />
      )}
    </div>
  );
}
