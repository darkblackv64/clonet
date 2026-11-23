"use client";

import { useState } from "react";

import Link from "next/link";

import { ArrowRight, X } from "lucide-react";

import { cn } from "@/lib/utils";

import { IntegrationIcon } from "./IntegrationIcon";

const BANNER_INTEGRATIONS = [
  { name: "HubSpot", icon: "hubspot" },
  { name: "Salesforce", icon: "salesforce" },
  { name: "Gmail", icon: "gmail" },
  { name: "Google Calendar", icon: "google-calendar" },
  { name: "Google Drive", icon: "google-drive" },
  { name: "Slack", icon: "slack" },
  { name: "Notion", icon: "notion" },
  { name: "Stripe", icon: "stripe" },
];

const MOBILE_INTEGRATIONS = [
  { name: "Salesforce", icon: "salesforce" },
  { name: "Slack", icon: "slack" },
  { name: "HubSpot", icon: "hubspot" },
];

export function IntegrationBanner() {
  const [isVisible, setIsVisible] = useState(true);

  const handleClose = (e: React.MouseEvent) => {
    e.preventDefault();
    e.stopPropagation();
    setIsVisible(false);
  };

  if (!isVisible) {
    return null;
  }

  return (
    <Link
      href="/settings/account/connections"
      className={cn(
        "connection-banner group",
        "flex items-center justify-between gap-3 md:gap-4",
        "px-4 py-3 md:px-5 md:py-4 rounded-lg",
        "bg-[var(--bg-banner)] backdrop-blur-sm",
        "border border-[var(--border-default)]",
        "transition-smooth cursor-pointer",
        "hover:bg-[var(--bg-hover)] hover:border-[var(--border-hover)]"
      )}
      role="link"
      aria-label="Manage integrations"
    >
      {/* Banner content */}
      <div className="flex items-center gap-2 md:gap-4 flex-1 min-w-0">
        {/* Text content - horizontal on mobile */}
        <p className="banner-title text-[13px] md:text-[14px] font-medium text-[var(--text-primary)] leading-tight flex-shrink-0">
          <span className="hidden md:inline">
            Get the most out of Clonett by connecting your tools
          </span>
          <span className="inline md:hidden">
            Connect your tools
          </span>
        </p>

        <div className="banner-logos flex items-center gap-2 md:gap-4 flex-shrink-0 ml-27 md:ml-33">
          {MOBILE_INTEGRATIONS.map((integration) => (
            <div
              key={`mobile-${integration.name}`}
              className={cn(
                "banner-logo opacity-90 group-hover:opacity-100 transition-opacity md:hidden"
              )}
            >
              <IntegrationIcon name={integration.icon} size={20} />
            </div>
          ))}

          {BANNER_INTEGRATIONS.map((integration, index) => (
            <div
              key={integration.name}
              className={cn(
                "banner-logo opacity-90 group-hover:opacity-100 transition-opacity",
                "hidden md:block",
                index >= 6 && "hidden lg:block"
              )}
            >
              <IntegrationIcon name={integration.icon} size={20} className="md:w-6 md:h-6" />
            </div>
          ))}
        </div>
      </div>

      <div className="flex items-center gap-2 flex-shrink-0">
        <ArrowRight
          className="hidden md:block size-5 text-[var(--text-secondary)] transition-transform group-hover:translate-x-1" 
          aria-hidden="true"
        />

        <button
          type="button"
          onClick={handleClose}
          className={cn(
            "p-1.5 rounded-md",
            "text-[var(--text-secondary)]",
            "transition-smooth",
            "hover:text-[var(--text-primary)] hover:bg-[var(--bg-hover)]"
          )}
          aria-label="Dismiss banner"
        >
          <X className="size-4" />
        </button>
      </div>
    </Link>
  );
}
