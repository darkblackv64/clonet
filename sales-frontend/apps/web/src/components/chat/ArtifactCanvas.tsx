"use client";

import React, { useState } from "react";
import {
  X,
  Code,
  Eye,
  Download,
  Copy,
  Check,
  FileText,
  ChevronLeft,
  ChevronRight,
} from "lucide-react";
import { cn } from "@/lib/utils";
import { MarkdownContent } from "./MarkdownContent";

export interface Artifact {
  id: string;
  filename: string;
  language: string;
  content: string;
}

interface ArtifactCanvasProps {
  artifacts: Artifact[];
  onClose: () => void;
  isOpen: boolean;
}

export const ArtifactCanvas = React.memo<ArtifactCanvasProps>(
  ({ artifacts, onClose, isOpen }) => {
    const [activeIndex, setActiveIndex] = useState(0);
    const [viewMode, setViewMode] = useState<"preview" | "code">("preview");
    const [copied, setCopied] = useState(false);

    if (!isOpen || artifacts.length === 0) return null;

    const activeArtifact = artifacts[activeIndex] || artifacts[0];

    const handleCopy = async () => {
      await navigator.clipboard.writeText(activeArtifact.content);
      setCopied(true);
      setTimeout(() => setCopied(false), 2000);
    };

    const handleDownload = () => {
      const blob = new Blob([activeArtifact.content], { type: "text/plain" });
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = activeArtifact.filename;
      document.body.appendChild(a);
      a.click();
      document.body.removeChild(a);
      URL.revokeObjectURL(url);
    };

    const isMarkdown =
      activeArtifact.filename.endsWith(".md") ||
      activeArtifact.language === "markdown";

    const canPreview = isMarkdown;

    return (
      <div
        className={cn(
          "fixed inset-y-0 right-0 z-50 flex flex-col",
          "w-full md:w-[500px] lg:w-[600px]",
          "bg-[var(--bg-primary)] border-l border-[var(--border-default)]",
          "shadow-2xl",
          "transform transition-transform duration-300",
          isOpen ? "translate-x-0" : "translate-x-full"
        )}
      >
        {/* Header */}
        <div className="flex items-center justify-between px-4 py-3 border-b border-[var(--border-default)] bg-[var(--bg-secondary)]">
          <div className="flex items-center gap-3">
            <FileText size={18} className="text-[var(--accent-primary)]" />
            <div>
              <h3 className="text-sm font-semibold text-[var(--text-primary)]">
                {activeArtifact.filename}
              </h3>
              <span className="text-xs text-[var(--text-tertiary)]">
                {activeArtifact.language}
              </span>
            </div>
          </div>
          <button
            onClick={onClose}
            className="p-1.5 rounded-lg hover:bg-[var(--bg-tertiary)] transition-colors"
          >
            <X size={18} className="text-[var(--text-secondary)]" />
          </button>
        </div>

        {/* Toolbar */}
        <div className="flex items-center justify-between px-4 py-2 border-b border-[var(--border-default)]">
          {/* Navigation */}
          {artifacts.length > 1 && (
            <div className="flex items-center gap-2">
              <button
                onClick={() => setActiveIndex((prev) => Math.max(0, prev - 1))}
                disabled={activeIndex === 0}
                className="p-1 rounded hover:bg-[var(--bg-tertiary)] disabled:opacity-50 transition-colors"
              >
                <ChevronLeft size={16} />
              </button>
              <span className="text-xs text-[var(--text-tertiary)]">
                {activeIndex + 1} / {artifacts.length}
              </span>
              <button
                onClick={() =>
                  setActiveIndex((prev) => Math.min(artifacts.length - 1, prev + 1))
                }
                disabled={activeIndex === artifacts.length - 1}
                className="p-1 rounded hover:bg-[var(--bg-tertiary)] disabled:opacity-50 transition-colors"
              >
                <ChevronRight size={16} />
              </button>
            </div>
          )}

          {/* View mode toggle */}
          <div className="flex items-center gap-1 ml-auto">
            {canPreview && (
              <div className="flex items-center rounded-lg border border-[var(--border-default)] bg-[var(--bg-tertiary)] p-0.5 mr-2">
                <button
                  onClick={() => setViewMode("preview")}
                  className={cn(
                    "flex items-center gap-1.5 px-2 py-1 rounded-md text-xs transition-all",
                    viewMode === "preview"
                      ? "bg-[var(--accent-primary)] text-white"
                      : "text-[var(--text-secondary)] hover:text-[var(--text-primary)]"
                  )}
                >
                  <Eye size={12} />
                  Preview
                </button>
                <button
                  onClick={() => setViewMode("code")}
                  className={cn(
                    "flex items-center gap-1.5 px-2 py-1 rounded-md text-xs transition-all",
                    viewMode === "code"
                      ? "bg-[var(--accent-primary)] text-white"
                      : "text-[var(--text-secondary)] hover:text-[var(--text-primary)]"
                  )}
                >
                  <Code size={12} />
                  Code
                </button>
              </div>
            )}

            <button
              onClick={handleCopy}
              className="p-2 rounded-lg hover:bg-[var(--bg-tertiary)] transition-colors"
              title="Copy to clipboard"
            >
              {copied ? (
                <Check size={16} className="text-emerald-500" />
              ) : (
                <Copy size={16} className="text-[var(--text-secondary)]" />
              )}
            </button>
            <button
              onClick={handleDownload}
              className="p-2 rounded-lg hover:bg-[var(--bg-tertiary)] transition-colors"
              title="Download file"
            >
              <Download size={16} className="text-[var(--text-secondary)]" />
            </button>
          </div>
        </div>

        {/* Content */}
        <div className="flex-1 overflow-auto p-4">
          {viewMode === "preview" && isMarkdown ? (
            <div className="prose prose-sm max-w-none">
              <MarkdownContent content={activeArtifact.content} />
            </div>
          ) : (
            <pre className="text-sm font-mono text-[var(--text-secondary)] whitespace-pre-wrap break-all leading-relaxed">
              <code>{activeArtifact.content}</code>
            </pre>
          )}
        </div>

        {/* File tabs (if multiple) */}
        {artifacts.length > 1 && (
          <div className="flex items-center gap-1 px-4 py-2 border-t border-[var(--border-default)] overflow-x-auto bg-[var(--bg-secondary)]">
            {artifacts.map((artifact, index) => (
              <button
                key={artifact.id}
                onClick={() => setActiveIndex(index)}
                className={cn(
                  "px-3 py-1.5 text-xs rounded-lg whitespace-nowrap transition-colors",
                  index === activeIndex
                    ? "bg-[var(--accent-primary)] text-white"
                    : "bg-[var(--bg-tertiary)] text-[var(--text-secondary)] hover:text-[var(--text-primary)]"
                )}
              >
                {artifact.filename}
              </button>
            ))}
          </div>
        )}
      </div>
    );
  }
);

ArtifactCanvas.displayName = "ArtifactCanvas";

