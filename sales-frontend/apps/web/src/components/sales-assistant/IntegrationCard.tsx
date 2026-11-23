"use client";

import { useState } from "react";

import { cn } from "@/lib/utils";
import { Skeleton } from "@/components/ui/skeleton";

import { IntegrationIcon } from "./IntegrationIcon";

interface IntegrationCardProps {
  name: string;
  icon: string;
  description: string;
  onIntegrate: (serviceName: string) => void;
  isConnected?: boolean;
  connectedEmail?: string | null;
  /** True until this integration's real status has been fetched at least
   * once. Renders a neutral skeleton instead of asserting "Not connected",
   * so the status never visibly flips right after the page loads. */
  isLoading?: boolean;
}

export function IntegrationCard({
  name,
  icon,
  description,
  onIntegrate,
  isConnected = false,
  connectedEmail = null,
  isLoading = false,
}: IntegrationCardProps) {
  const [isConnecting, setIsConnecting] = useState(false);

  const handleConnect = () => {
    setIsConnecting(true);
    onIntegrate(name);

    setTimeout(() => {
      setIsConnecting(false);
    }, 1000);
  };

  return (
    <div
      className={cn(
        "integration-card",
        "flex flex-col items-center text-center",
        "p-5 md:p-7 rounded-xl",
        "min-h-[200px] md:min-h-[220px]",
        "bg-[var(--bg-secondary)] border border-[var(--border-card)]",
        "transition-card",
        "hover:-translate-y-1 hover:shadow-[0_8px_24px_rgba(0,0,0,0.08)]",
        "hover:border-[var(--border-hover)]"
      )}
    >
      {/* Icon */}
      <div className="integration-icon mb-3">
        <IntegrationIcon name={icon} size={48} className="md:w-14 md:h-14" />
      </div>

      {/* Title */}
      <h3 className="integration-title text-[16px] md:text-[18px] font-semibold text-[var(--text-primary)] mb-1.5">
        {name}
      </h3>

      {/* Status — a quiet inline indicator rather than a shouty pill, so a
          grid of 8 of these doesn't read as 8 warnings. */}
      <div className="mb-2 flex min-h-[18px] items-center justify-center gap-1.5">
        {isLoading ? (
          <Skeleton className="h-3.5 w-24 rounded-full" />
        ) : (
          <>
            <span
              className={cn(
                "inline-block h-1.5 w-1.5 rounded-full",
                isConnected ? "bg-emerald-500" : "bg-[var(--text-tertiary)]/40"
              )}
            />
            <span
              className={cn(
                "text-[12px]",
                isConnected
                  ? "font-medium text-emerald-600"
                  : "text-[var(--text-tertiary)]"
              )}
            >
              {isConnected ? "Connected" : "Not connected"}
            </span>
          </>
        )}
      </div>

      {/* Description */}
      <p className="integration-description text-[13px] md:text-[14px] text-[var(--text-secondary)] leading-relaxed mb-1 flex-1">
        {description}
      </p>

      {/* Connected account, when there is one — kept separate from the
          status line above so a long email never pushes the dot/label
          off-center. */}
      <div className="mb-4 h-4">
        {isConnected && connectedEmail && (
          <p
            className="max-w-full truncate text-[11px] text-[var(--text-tertiary)]"
            title={connectedEmail}
          >
            {connectedEmail}
          </p>
        )}
      </div>

      {/* Connect/Disconnect Button */}
      {isLoading ? (
        <Skeleton className="h-[46px] w-full rounded-lg" />
      ) : (
        <button
          type="button"
          onClick={handleConnect}
          disabled={isConnecting}
          className={cn(
            "integration-button",
            "w-full py-3 px-6 rounded-lg text-[14px] md:text-[15px] font-medium",
            "transition-smooth",
            "disabled:opacity-60 disabled:cursor-not-allowed",
            isConnected
              ? "bg-red-500/10 text-red-500 border border-red-500/30 hover:bg-red-500/20"
              : "bg-[var(--accent-primary)] text-white hover:bg-[var(--accent-hover)] active:bg-[var(--accent-active)]"
          )}
        >
          {isConnecting ? "Processing..." : isConnected ? "Disconnect" : "Connect"}
        </button>
      )}
    </div>
  );
}
