"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { CheckCircle2, X } from "lucide-react";

import { IntegrationIcon } from "@/components/sales-assistant";
import { apiClient } from "@/lib/api-client";
import type { OAuthIntegrationProvider } from "@/lib/types";

interface ProviderInfo {
  label: string;
  icon: string;
}

// Keeping this local rather than importing the Settings page's integration
// list: that list also carries Stripe (key-based, not OAuth) and
// connect-flow logic this popup doesn't need — a flat name/icon lookup for
// the 7 OAuth providers the agent can actually request is simpler than
// threading a shared type through both call sites for two fields.
const PROVIDER_INFO: Record<OAuthIntegrationProvider, ProviderInfo> = {
  hubspot: { label: "HubSpot", icon: "hubspot" },
  salesforce: { label: "Salesforce", icon: "salesforce" },
  calendar: { label: "Google Calendar", icon: "google-calendar" },
  gmail: { label: "Gmail", icon: "gmail" },
  drive: { label: "Google Drive", icon: "google-drive" },
  slack: { label: "Slack", icon: "slack" },
  notion: { label: "Notion", icon: "notion" },
};

function isOAuthProvider(value: string): value is OAuthIntegrationProvider {
  return value in PROVIDER_INFO;
}

const POLL_INTERVAL_MS = 1500;

interface IntegrationConnectPopupProps {
  /** Provider slug the agent asked to connect, e.g. "gmail". */
  provider: string;
  /** User dismissed it without connecting. */
  onClose: () => void;
  /** The popup confirmed the connection actually succeeded. */
  onConnected: (provider: string) => void;
}

export function IntegrationConnectPopup({
  provider,
  onClose,
  onConnected,
}: IntegrationConnectPopupProps) {
  const [phase, setPhase] = useState<"idle" | "waiting" | "connected">("idle");
  const popupRef = useRef<Window | null>(null);
  const pollRef = useRef<ReturnType<typeof setInterval> | null>(null);

  const stopPolling = useCallback(() => {
    if (pollRef.current !== null) {
      clearInterval(pollRef.current);
      pollRef.current = null;
    }
  }, []);

  useEffect(() => stopPolling, [stopPolling]);

  if (!isOAuthProvider(provider)) {
    // Shouldn't happen — the backend tool validates provider — but render
    // nothing rather than crash on an unrecognized slug.
    return null;
  }
  const info = PROVIDER_INFO[provider];

  const handleConnect = async () => {
    try {
      const { authorization_url } = await apiClient.integrations.authUrl(provider);
      const popup = window.open(
        authorization_url,
        "clonet-integration-connect",
        "width=520,height=680"
      );
      popupRef.current = popup;
      setPhase("waiting");

      pollRef.current = setInterval(async () => {
        if (popup?.closed) {
          // User closed the popup themselves without finishing — let them
          // retry instead of polling forever.
          stopPolling();
          setPhase("idle");
          return;
        }
        try {
          const status = await apiClient.integrations.status(provider);
          if (status.connected) {
            stopPolling();
            popup?.close();
            setPhase("connected");
            setTimeout(() => onConnected(provider), 900);
          }
        } catch (error) {
          console.error(`Failed to poll ${provider} status:`, error);
        }
      }, POLL_INTERVAL_MS);
    } catch (error) {
      console.error(`Failed to start ${provider} auth:`, error);
      setPhase("idle");
    }
  };

  const handleClose = () => {
    stopPolling();
    popupRef.current?.close();
    onClose();
  };

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/40 p-4"
      role="dialog"
      aria-modal="true"
    >
      <div className="relative w-full max-w-[360px] rounded-xl border border-[var(--border-card)] bg-[var(--bg-secondary)] p-6 text-center shadow-[0_16px_40px_rgba(0,0,0,0.25)]">
        <button
          type="button"
          onClick={handleClose}
          aria-label="Close"
          className="absolute right-3 top-3 text-[var(--text-tertiary)] transition-smooth hover:text-[var(--text-primary)]"
        >
          <X size={18} />
        </button>

        <div className="mb-4 flex justify-center">
          <IntegrationIcon name={info.icon} size={48} />
        </div>

        {phase === "connected" ? (
          <>
            <CheckCircle2 className="mx-auto mb-3 text-emerald-500" size={32} />
            <h2 className="mb-1 text-[16px] font-semibold text-[var(--text-primary)]">
              {info.label} connected
            </h2>
            <p className="text-[13px] text-[var(--text-secondary)]">
              Picking up where you left off…
            </p>
          </>
        ) : (
          <>
            <h2 className="mb-1 text-[16px] font-semibold text-[var(--text-primary)]">
              Connect {info.label}
            </h2>
            <p className="mb-5 text-[13px] text-[var(--text-secondary)]">
              {phase === "waiting"
                ? `Finish connecting in the window that opened — this'll pick up automatically.`
                : `Clonett needs access to your ${info.label} account to do that.`}
            </p>
            <button
              type="button"
              onClick={handleConnect}
              disabled={phase === "waiting"}
              className="w-full rounded-lg bg-[var(--accent-primary)] py-2.5 px-5 text-[14px] font-medium text-white transition-smooth hover:bg-[var(--accent-hover)] disabled:cursor-not-allowed disabled:opacity-60"
            >
              {phase === "waiting" ? "Waiting for you to connect…" : `Connect ${info.label}`}
            </button>
          </>
        )}
      </div>
    </div>
  );
}
