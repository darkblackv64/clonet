"use client";

import { ArrowLeft } from "lucide-react";
import Link from "next/link";
import { Suspense, useCallback, useEffect, useState } from "react";
import { useRouter, useSearchParams } from "next/navigation";

import { MainContent } from "@/components/layout";
import { IntegrationCard } from "@/components/sales-assistant";
import { StripeKeyModal } from "@/components/integrations/StripeKeyModal";
import { apiClient } from "@/lib/api-client";
import type {
  IntegrationProvider,
  IntegrationStatus,
  OAuthIntegrationProvider,
} from "@/lib/types";

interface IntegrationConfig {
  name: string;
  icon: string;
  description: string;
  provider: IntegrationProvider;
  connectMode: "oauth" | "stripe";
}

const INTEGRATIONS: readonly IntegrationConfig[] = [
  {
    name: "HubSpot",
    icon: "hubspot",
    description: "Sync contacts, deals, pipeline data, and activities",
    provider: "hubspot",
    connectMode: "oauth",
  },
  {
    name: "Salesforce",
    icon: "salesforce",
    description:
      "Connect your CRM for deal tracking, forecasting, and account management",
    provider: "salesforce",
    connectMode: "oauth",
  },
  {
    name: "Google Calendar",
    icon: "google-calendar",
    description:
      "Calendar management, meeting notifications & better meeting context",
    provider: "calendar",
    connectMode: "oauth",
  },
  {
    name: "Gmail",
    icon: "gmail",
    description:
      "Read and send emails. Stay on top of your inbox, draft emails & more",
    provider: "gmail",
    connectMode: "oauth",
  },
  {
    name: "Google Drive",
    icon: "google-drive",
    description: "Access and manage your files, documents, and folders",
    provider: "drive",
    connectMode: "oauth",
  },
  {
    name: "Slack",
    icon: "slack",
    description: "Search messages for deal context and customer mentions",
    provider: "slack",
    connectMode: "oauth",
  },
  {
    name: "Notion",
    icon: "notion",
    description: "Search, create, and edit content in Notion",
    provider: "notion",
    connectMode: "oauth",
  },
  {
    name: "Stripe",
    icon: "stripe",
    description: "Access customers, payments, and subscriptions",
    provider: "stripe",
    connectMode: "stripe",
  },
];

const EMPTY_STATUS: IntegrationStatus = { connected: false, email: null };

export default function ConnectionsPage() {
  return (
    <Suspense fallback={null}>
      <ConnectionsPageContent />
    </Suspense>
  );
}

function ConnectionsPageContent() {
  const router = useRouter();
  const searchParams = useSearchParams();
  // `null` means "haven't heard back from the server for this provider
  // yet" — rendered as a loading skeleton, never as "Not connected", so
  // the badge never visibly flips a second after the page loads.
  const [statuses, setStatuses] = useState<
    Record<IntegrationProvider, IntegrationStatus | null>
  >(() =>
    INTEGRATIONS.reduce(
      (acc, entry) => {
        acc[entry.provider] = null;
        return acc;
      },
      {} as Record<IntegrationProvider, IntegrationStatus | null>
    )
  );
  const [showStripeModal, setShowStripeModal] = useState(false);

  useEffect(() => {
    let cancelled = false;
    const load = async () => {
      try {
        const results = await Promise.all(
          INTEGRATIONS.map(async ({ provider }) => {
            try {
              const status = await apiClient.integrations.status(provider);
              return [provider, status] as const;
            } catch (error) {
              console.error(`Failed to load ${provider} status:`, error);
              return [provider, EMPTY_STATUS] as const;
            }
          })
        );
        if (cancelled) return;
        setStatuses((prev) => {
          const next = { ...prev };
          for (const [provider, status] of results) {
            next[provider] = status;
          }
          return next;
        });
      } catch (error) {
        console.error("Failed to load integration statuses:", error);
      }
    };
    void load();
    return () => {
      cancelled = true;
    };
  }, [searchParams]);

  const connectOAuth = useCallback(
    async (provider: OAuthIntegrationProvider) => {
      try {
        const { authorization_url } =
          await apiClient.integrations.authUrl(provider);
        window.location.href = authorization_url;
      } catch (error) {
        console.error(`Failed to initiate ${provider} auth:`, error);
      }
    },
    []
  );

  const disconnect = useCallback(async (provider: IntegrationProvider) => {
    try {
      await apiClient.integrations.disconnect(provider);
      setStatuses((prev) => ({ ...prev, [provider]: EMPTY_STATUS }));
    } catch (error) {
      console.error(`Failed to disconnect ${provider}:`, error);
    }
  }, []);

  const handleStripeSubmit = async (apiKey: string) => {
    setShowStripeModal(false);
    try {
      const data = await apiClient.integrations.connectStripe(apiKey);
      setStatuses((prev) => ({
        ...prev,
        stripe: { connected: true, email: data.email },
      }));
      const email = data.email ?? "";
      router.push(`/integration-success?service=stripe&email=${email}`);
    } catch (error) {
      const message =
        error instanceof Error ? error.message : "Failed to connect Stripe";
      alert(message);
    }
  };

  const handleIntegrate = useCallback(
    (serviceName: string) => {
      const entry = INTEGRATIONS.find((item) => item.name === serviceName);
      if (!entry) {
        console.log(`Integration for ${serviceName} not implemented yet`);
        return;
      }
      const isConnected = statuses[entry.provider]?.connected ?? false;
      if (isConnected) {
        void disconnect(entry.provider);
        return;
      }
      if (entry.connectMode === "stripe") {
        setShowStripeModal(true);
        return;
      }
      void connectOAuth(entry.provider as OAuthIntegrationProvider);
    },
    [connectOAuth, disconnect, statuses]
  );

  return (
    <MainContent>
      <header className="page-header mb-12">
        {/* This page has no other way back to the main chat -- the
            sidebar is collapsed by default (and stays collapsed on any
            viewport under 1200px) until the hamburger toggle is used, so
            relying on it alone is easy to miss. */}
        <Link
          href="/"
          className="inline-flex items-center gap-1.5 text-sm text-[var(--text-secondary)] hover:text-[var(--text-primary)] mb-4"
        >
          <ArrowLeft size={14} />
          Back to chat
        </Link>
        <h1 className="text-[24px] md:text-[32px] font-semibold text-[var(--text-primary)] mb-2">
          Connect your accounts
        </h1>
        <p className="text-[14px] md:text-[16px] text-[var(--text-secondary)]">
          Enable agents to read, and act on your data.
        </p>
      </header>

      <section className="integrations-section mb-16">
        <div className="integration-grid grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4 md:gap-6">
          {INTEGRATIONS.map((integration) => {
            const status = statuses[integration.provider];
            return (
              <IntegrationCard
                key={integration.name}
                name={integration.name}
                icon={integration.icon}
                description={integration.description}
                onIntegrate={handleIntegrate}
                isConnected={status?.connected ?? false}
                connectedEmail={status?.email ?? null}
                isLoading={status === null}
              />
            );
          })}
        </div>
      </section>

      <StripeKeyModal
        isOpen={showStripeModal}
        onClose={() => setShowStripeModal(false)}
        onSubmit={handleStripeSubmit}
      />
    </MainContent>
  );
}
