"use client";

import React from "react";

interface MarkdownContentProps {
  content: string;
}

export const MarkdownContent = React.memo<MarkdownContentProps>(({ content }) => {
  const renderMarkdown = (text: string) => {
    const lines = text.split("\n");
    const elements: React.ReactNode[] = [];
    let inCodeBlock = false;
    let codeBlockContent: string[] = [];

    lines.forEach((line, index) => {
      if (line.startsWith("```")) {
        if (!inCodeBlock) {
          inCodeBlock = true;
          codeBlockContent = [];
        } else {
          inCodeBlock = false;
          elements.push(
            <pre
              key={`code-${index}`}
              className="my-2 overflow-x-auto rounded-lg bg-[var(--bg-tertiary)] p-3 text-xs"
            >
              <code className="text-[var(--text-secondary)]">
                {codeBlockContent.join("\n")}
              </code>
            </pre>
          );
        }
        return;
      }

      if (inCodeBlock) {
        codeBlockContent.push(line);
        return;
      }

      if (line.startsWith("### ")) {
        elements.push(
          <h3 key={index} className="mt-4 mb-2 text-base font-semibold text-[var(--text-primary)]">
            {line.slice(4)}
          </h3>
        );
        return;
      }
      if (line.startsWith("## ")) {
        elements.push(
          <h2 key={index} className="mt-4 mb-2 text-lg font-semibold text-[var(--text-primary)]">
            {line.slice(3)}
          </h2>
        );
        return;
      }
      if (line.startsWith("# ")) {
        elements.push(
          <h1 key={index} className="mt-4 mb-2 text-xl font-bold text-[var(--text-primary)]">
            {line.slice(2)}
          </h1>
        );
        return;
      }

      if (line.match(/^[\-\*]\s/)) {
        elements.push(
          <li key={index} className="ml-4 text-sm text-[var(--text-secondary)]">
            {renderInlineMarkdown(line.slice(2))}
          </li>
        );
        return;
      }
      if (line.match(/^\d+\.\s/)) {
        elements.push(
          <li key={index} className="ml-4 list-decimal text-sm text-[var(--text-secondary)]">
            {renderInlineMarkdown(line.replace(/^\d+\.\s/, ""))}
          </li>
        );
        return;
      }

      if (line.trim() === "") {
        elements.push(<br key={index} />);
        return;
      }

      elements.push(
        <p key={index} className="text-sm text-[var(--text-secondary)] leading-relaxed">
          {renderInlineMarkdown(line)}
        </p>
      );
    });

    return elements;
  };

  const renderInlineMarkdown = (text: string): React.ReactNode => {
    const parts = text.split(/(`[^`]+`)/g);
    
    return parts.map((part, i) => {
      if (part.startsWith("`") && part.endsWith("`")) {
        return (
          <code
            key={i}
            className="mx-0.5 rounded bg-[var(--bg-tertiary)] px-1.5 py-0.5 text-xs font-mono text-[var(--accent-primary)]"
          >
            {part.slice(1, -1)}
          </code>
        );
      }

      let processed: React.ReactNode = part;
      if (part.includes("**")) {
        const boldParts = part.split(/(\*\*[^*]+\*\*)/g);
        processed = boldParts.map((bp, j) => {
          if (bp.startsWith("**") && bp.endsWith("**")) {
            return <strong key={j} className="font-semibold">{bp.slice(2, -2)}</strong>;
          }
          return bp;
        });
      }

      return <React.Fragment key={i}>{processed}</React.Fragment>;
    });
  };

  return <div className="prose-sm">{renderMarkdown(content)}</div>;
});

MarkdownContent.displayName = "MarkdownContent";

