"use client";

import { Check, Code, Copy, Download, Eye, FileText, X } from "lucide-react";
import { useState } from "react";

import { cn } from "@/lib/utils";

import { MarkdownContent } from "./MarkdownContent";
import { StatusDot } from "./StatusDot";

export type CanvasViewMode = "preview" | "code";

export interface CanvasPaneProps {
  title: string;
  content: string;
  isLoading: boolean;
  statusText: string;
  onClose: () => void;
}

export function CanvasPane({
  title,
  content,
  isLoading,
  statusText,
  onClose,
}: CanvasPaneProps) {
  const [viewMode, setViewMode] = useState<CanvasViewMode>("preview");
  const [copied, setCopied] = useState(false);

  const handleCopy = async () => {
    await navigator.clipboard.writeText(content);
    setCopied(true);
    setTimeout(() => setCopied(false), 2000);
  };

  const handleDownload = () => {
    const blob = new Blob([content], { type: "text/plain" });
    const url = URL.createObjectURL(blob);
    const anchor = document.createElement("a");
    anchor.href = url;
    anchor.download = "output.md";
    document.body.appendChild(anchor);
    anchor.click();
    document.body.removeChild(anchor);
    URL.revokeObjectURL(url);
  };

  return (
    <div className="w-full md:w-1/2 flex flex-col bg-[var(--bg-secondary)]">
      <div className="flex items-center justify-between px-4 py-3 border-b border-[var(--border-default)] bg-[var(--bg-primary)]">
        <div className="flex items-center gap-3">
          <FileText size={18} className="text-[var(--accent-primary)]" />
          <div>
            <h3 className="text-sm font-semibold text-[var(--text-primary)]">
              {title}
            </h3>
            <StatusDot
              tone={isLoading ? "active" : "ready"}
              label={statusText}
            />
          </div>
        </div>

        <div className="flex items-center gap-1">
          <ViewModeToggle value={viewMode} onChange={setViewMode} />
          <CanvasAction
            title="Copy"
            disabled={!content}
            onClick={handleCopy}
            icon={
              copied ? (
                <Check size={16} className="text-emerald-500" />
              ) : (
                <Copy size={16} className="text-[var(--text-secondary)]" />
              )
            }
          />
          <CanvasAction
            title="Download"
            disabled={!content}
            onClick={handleDownload}
            icon={
              <Download size={16} className="text-[var(--text-secondary)]" />
            }
          />
          <CanvasAction
            title="Close"
            onClick={onClose}
            icon={<X size={16} className="text-[var(--text-secondary)]" />}
          />
        </div>
      </div>

      <div className="flex-1 overflow-y-auto p-6">
        {content ? (
          viewMode === "preview" ? (
            <div className="prose prose-sm max-w-none">
              <MarkdownContent content={content} />
            </div>
          ) : (
            <pre className="text-sm font-mono text-[var(--text-secondary)] whitespace-pre-wrap break-words leading-relaxed">
              {content}
            </pre>
          )
        ) : (
          <CanvasEmptyState isLoading={isLoading} />
        )}
      </div>
    </div>
  );
}

interface ViewModeToggleProps {
  value: CanvasViewMode;
  onChange: (mode: CanvasViewMode) => void;
}

function ViewModeToggle({ value, onChange }: ViewModeToggleProps) {
  return (
    <div className="flex items-center rounded-lg border border-[var(--border-default)] bg-[var(--bg-tertiary)] p-0.5 mr-2">
      <ViewModeButton
        active={value === "preview"}
        onClick={() => onChange("preview")}
        icon={<Eye size={12} />}
        label="Preview"
      />
      <ViewModeButton
        active={value === "code"}
        onClick={() => onChange("code")}
        icon={<Code size={12} />}
        label="Code"
      />
    </div>
  );
}

interface ViewModeButtonProps {
  active: boolean;
  onClick: () => void;
  icon: React.ReactNode;
  label: string;
}

function ViewModeButton({ active, onClick, icon, label }: ViewModeButtonProps) {
  return (
    <button
      type="button"
      onClick={onClick}
      className={cn(
        "flex items-center gap-1 px-2 py-1 rounded-md text-xs transition-all",
        active
          ? "bg-[var(--accent-primary)] text-white"
          : "text-[var(--text-secondary)] hover:text-[var(--text-primary)]"
      )}
    >
      {icon}
      {label}
    </button>
  );
}

interface CanvasActionProps {
  title: string;
  disabled?: boolean;
  onClick: () => void;
  icon: React.ReactNode;
}

function CanvasAction({ title, disabled, onClick, icon }: CanvasActionProps) {
  return (
    <button
      type="button"
      onClick={onClick}
      disabled={disabled}
      title={title}
      className="p-2 rounded-lg hover:bg-[var(--bg-tertiary)] transition-colors disabled:opacity-50"
    >
      {icon}
    </button>
  );
}

interface CanvasEmptyStateProps {
  isLoading: boolean;
}

function CanvasEmptyState({ isLoading }: CanvasEmptyStateProps) {
  return (
    <div className="flex flex-col items-center justify-center h-full text-center">
      <FileText size={48} className="text-[var(--text-tertiary)] mb-4" />
      <p className="text-[var(--text-tertiary)] text-sm">
        {isLoading
          ? "Waiting for output..."
          : "Send a message to see the output here"}
      </p>
    </div>
  );
}
