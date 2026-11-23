"use client";

import React, { useState } from "react";
import { ChevronDown, ChevronUp, Bot, Loader2, CheckCircle2 } from "lucide-react";
import type { SubAgent } from "@/lib/deep-agent-types";

interface SubAgentCardProps {
  subAgent: SubAgent;
}

export const SubAgentCard = React.memo<SubAgentCardProps>(({ subAgent }) => {
  const [isExpanded, setIsExpanded] = useState(true);

  const statusIcon = () => {
    switch (subAgent.status) {
      case "completed":
        return <CheckCircle2 size={16} className="text-emerald-500" />;
      case "active":
      case "pending":
        return <Loader2 size={16} className="animate-spin text-[var(--accent-primary)]" />;
      default:
        return <Bot size={16} className="text-[var(--accent-primary)]" />;
    }
  };

  const extractContent = (data: unknown): string => {
    if (typeof data === "string") return data;
    if (data && typeof data === "object") {
      const obj = data as Record<string, unknown>;
      if (obj.description && typeof obj.description === "string") return obj.description;
      if (obj.prompt && typeof obj.prompt === "string") return obj.prompt;
      if (obj.result && typeof obj.result === "string") return obj.result;
      return JSON.stringify(data, null, 2);
    }
    return JSON.stringify(data, null, 2);
  };

  return (
    <div className="w-full overflow-hidden rounded-xl border border-[var(--border-default)] bg-[var(--bg-secondary)]">
      <button
        type="button"
        onClick={() => setIsExpanded(!isExpanded)}
        className="flex w-full items-center justify-between gap-2 px-4 py-3 text-left hover:bg-[var(--bg-tertiary)] transition-colors"
      >
        <div className="flex items-center gap-3">
          {statusIcon()}
          <div>
            <span className="text-sm font-semibold text-[var(--text-primary)]">
              {subAgent.subAgentName}
            </span>
            <span className="ml-2 text-xs text-[var(--text-tertiary)]">
              {subAgent.status === "completed" ? "Completed" : subAgent.status === "active" ? "Working..." : "Pending"}
            </span>
          </div>
        </div>
        {isExpanded ? (
          <ChevronUp size={16} className="text-[var(--text-tertiary)]" />
        ) : (
          <ChevronDown size={16} className="text-[var(--text-tertiary)]" />
        )}
      </button>

      {isExpanded && (
        <div className="border-t border-[var(--border-default)] p-4 space-y-4">
          <div>
            <h4 className="mb-2 text-[10px] font-semibold uppercase tracking-wider text-[var(--text-tertiary)]">
              Task
            </h4>
            <p className="text-sm text-[var(--text-secondary)] whitespace-pre-wrap">
              {extractContent(subAgent.input)}
            </p>
          </div>
          {Boolean(subAgent.output) && (
            <div>
              <h4 className="mb-2 text-[10px] font-semibold uppercase tracking-wider text-[var(--text-tertiary)]">
                Result
              </h4>
              <p className="text-sm text-[var(--text-secondary)] whitespace-pre-wrap max-h-60 overflow-y-auto">
                {extractContent(subAgent.output)}
              </p>
            </div>
          )}
        </div>
      )}
    </div>
  );
});

SubAgentCard.displayName = "SubAgentCard";

