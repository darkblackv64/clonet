"use client";

import React, { useState, useMemo } from "react";
import {
  ChevronDown,
  ChevronUp,
  Loader2,
  CheckCircle2,
  AlertCircle,
  Terminal,
} from "lucide-react";
import type { ToolCall } from "@/lib/deep-agent-types";
import { cn } from "@/lib/utils";

interface ToolCallBoxProps {
  toolCall: ToolCall;
}

export const ToolCallBox = React.memo<ToolCallBoxProps>(({ toolCall }) => {
  const [isExpanded, setIsExpanded] = useState(false);

  const { name, args, result, status } = useMemo(() => {
    return {
      name: toolCall.name || "Unknown Tool",
      args: toolCall.args || {},
      result: toolCall.result,
      status: toolCall.status || "completed",
    };
  }, [toolCall]);

  const statusIcon = useMemo(() => {
    switch (status) {
      case "completed":
        return <CheckCircle2 size={14} className="text-emerald-500" />;
      case "error":
        return <AlertCircle size={14} className="text-red-500" />;
      case "pending":
        return <Loader2 size={14} className="animate-spin text-[var(--accent-primary)]" />;
      default:
        return <Terminal size={14} className="text-[var(--text-tertiary)]" />;
    }
  }, [status]);

  const hasContent = result || Object.keys(args).length > 0;

  return (
    <div
      className={cn(
        "w-full overflow-hidden rounded-lg border border-[var(--border-default)] transition-colors duration-200",
        isExpanded && hasContent && "bg-[var(--bg-tertiary)]"
      )}
    >
      <button
        type="button"
        onClick={() => setIsExpanded(!isExpanded)}
        disabled={!hasContent}
        className={cn(
          "flex w-full items-center justify-between gap-2 px-3 py-2 text-left",
          "hover:bg-[var(--bg-tertiary)] transition-colors",
          !hasContent && "cursor-default"
        )}
      >
        <div className="flex items-center gap-2">
          {statusIcon}
          <span className="text-sm font-medium text-[var(--text-primary)]">
            {name}
          </span>
        </div>
        {hasContent && (
          isExpanded ? (
            <ChevronUp size={14} className="text-[var(--text-tertiary)]" />
          ) : (
            <ChevronDown size={14} className="text-[var(--text-tertiary)]" />
          )
        )}
      </button>

      {isExpanded && hasContent && (
        <div className="px-3 pb-3 space-y-3">
          {Object.keys(args).length > 0 && (
            <div>
              <h4 className="mb-1 text-[10px] font-semibold uppercase tracking-wider text-[var(--text-tertiary)]">
                Arguments
              </h4>
              <pre className="overflow-x-auto whitespace-pre-wrap break-all rounded border border-[var(--border-default)] bg-[var(--bg-secondary)] p-2 font-mono text-xs text-[var(--text-secondary)]">
                {JSON.stringify(args, null, 2)}
              </pre>
            </div>
          )}
          {result && (
            <div>
              <h4 className="mb-1 text-[10px] font-semibold uppercase tracking-wider text-[var(--text-tertiary)]">
                Result
              </h4>
              <pre className="overflow-x-auto whitespace-pre-wrap break-all rounded border border-[var(--border-default)] bg-[var(--bg-secondary)] p-2 font-mono text-xs text-[var(--text-secondary)] max-h-40 overflow-y-auto">
                {typeof result === "string" ? result : JSON.stringify(result, null, 2)}
              </pre>
            </div>
          )}
        </div>
      )}
    </div>
  );
});

ToolCallBox.displayName = "ToolCallBox";

