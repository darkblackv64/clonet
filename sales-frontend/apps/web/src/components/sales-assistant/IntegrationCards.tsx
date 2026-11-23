"use client";

import { IntegrationCard } from "./IntegrationCard";

const INTEGRATIONS = [
  {
    name: "HubSpot",
    icon: "hubspot",
    description: "Sync contacts, deals, pipeline data, and activities",
  },
  {
    name: "Salesforce",
    icon: "salesforce",
    description: "Connect your CRM for deal tracking, forecasting, and account management",
  },
  {
    name: "Google Calendar",
    icon: "google-calendar",
    description: "Sync meetings, schedule follow-ups, and manage your sales calendar",
  },
];

interface IntegrationCardsProps {
  onIntegrate: (serviceName: string) => void;
}

export function IntegrationCards({ onIntegrate }: IntegrationCardsProps) {
  return (
    <section className="w-full">
      {/* Section Header */}
      <div className="mb-8">
        <h2 className="text-[24px] md:text-[28px] font-semibold text-[var(--text-primary)] mb-2">
          Connect Your Sales Tools
        </h2>
        <p className="text-[14px] text-[var(--text-secondary)]">
          Integrate with your CRM and productivity tools to unlock AI-powered insights
        </p>
      </div>

      {/* Cards Grid */}
      <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-5 md:gap-6">
        {INTEGRATIONS.map((integration) => (
          <IntegrationCard
            key={integration.name}
            name={integration.name}
            icon={integration.icon}
            description={integration.description}
            onIntegrate={onIntegrate}
          />
        ))}
      </div>
    </section>
  );
}


