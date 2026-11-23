"use client";

import { cn } from "@/lib/utils";

import { IntegrationIcon } from "./IntegrationIcon";
import { PromptActionIcon } from "./PromptActionIcon";

interface PromptCardProps {
  text: string;
  icons: string[];
  onClick: () => void;
}

export function PromptCard({ text, icons, onClick }: PromptCardProps) {
  const handleKeyDown = (e: React.KeyboardEvent) => {
    if (e.key === "Enter" || e.key === " ") {
      e.preventDefault();
      onClick();
    }
  };

  return (
    <button
      type="button"
      onClick={onClick}
      onKeyDown={handleKeyDown}
      className={cn(
        "quick-action-card",
        "flex items-center justify-between w-full",
        "px-4 py-4 rounded-xl",
        "bg-[var(--bg-secondary)] border border-[var(--border-card)]",
        "min-h-[60px]",
        "transition-card",
        "hover:bg-[var(--bg-hover)] hover:translate-x-1 hover:border-[var(--border-card-hover)]",
        "active:scale-[0.99]",
        "text-left cursor-pointer group",
        "focus:outline-none focus-visible:ring-2 focus-visible:ring-[var(--accent-primary)]"
      )}
      role="button"
      tabIndex={0}
      aria-label={`${text} - Click to populate chat with detailed prompt`}
    >
      <span className="action-text text-[14px] md:text-[15px] font-medium text-[var(--text-primary)] leading-tight">
        {text}
      </span>

      <div className="action-icons flex items-center gap-1.5 md:gap-2 ml-3 opacity-70 group-hover:opacity-100 transition-smooth">
        {icons.map((icon, index) => (
          <span
            key={`${icon}-${index}`}
            className={cn(index >= 3 && "hidden md:block")}
          >
            {isIntegrationIcon(icon) ? (
              <IntegrationIcon name={icon} size={20} className="md:w-6 md:h-6" />
            ) : (
              <PromptActionIcon name={icon} size={20} className="md:w-6 md:h-6" />
            )}
          </span>
        ))}
      </div>
    </button>
  );
}

function isIntegrationIcon(name: string): boolean {
  const integrationIcons = [
    "hubspot",
    "salesforce",
    "google-calendar",
    "gmail",
    "microsoft-365",
    "outlook",
    "linkedin",
    "zoom",
    "slack",
    "google-docs",
  ];
  return integrationIcons.includes(name);
}
