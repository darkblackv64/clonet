"use client";

import Image from "next/image";

import {
  Calendar,
  CheckSquare,
  Cloud,
  Mail,
  MessageSquare,
} from "lucide-react";

type IntegrationName =
  | "hubspot"
  | "salesforce"
  | "google-calendar"
  | "gmail"
  | "google-drive"
  | "slack"
  | "notion"
  | "stripe";

interface IntegrationIconProps {
  name: IntegrationName | string;
  size?: number;
  className?: string;
}

export function IntegrationIcon({ name, size = 24, className = "" }: IntegrationIconProps) {
  const iconStyle = { width: size, height: size };

  switch (name) {
    case "hubspot":
      return (
        <Image
          src="/integrations-logos/hubspot.svg"
          alt="HubSpot"
          width={size}
          height={size}
          className={className}
          style={iconStyle}
        />
      );

    case "salesforce":
      return (
        <Image
          src="/integrations-logos/salesforce.svg"
          alt="Salesforce"
          width={size}
          height={size}
          className={className}
          style={iconStyle}
        />
      );

    case "google-calendar":
      return (
        <Image
          src="/integrations-logos/google-calendar.svg"
          alt="Google Calendar"
          width={size}
          height={size}
          className={className}
          style={iconStyle}
        />
      );

    case "gmail":
      return (
        <Image
          src="/integrations-logos/gmail.svg"
          alt="Gmail"
          width={size}
          height={size}
          className={className}
          style={iconStyle}
        />
      );

    case "slack":
      return (
        <Image
          src="/integrations-logos/slack.svg"
          alt="Slack"
          width={size}
          height={size}
          className={className}
          style={iconStyle}
        />
      );

    case "google-drive":
      return (
        <Image
          src="/integrations-logos/google-drive.svg"
          alt="Google Drive"
          width={size}
          height={size}
          className={className}
          style={iconStyle}
        />
      );

    case "notion":
      return (
        <Image
          src="/integrations-logos/notion.svg"
          alt="Notion"
          width={size}
          height={size}
          className={className}
          style={iconStyle}
        />
      );

    case "stripe":
      return (
        <Image
          src="/integrations-logos/stripe.svg"
          alt="Stripe"
          width={size}
          height={size}
          className={className}
          style={iconStyle}
        />
      );

    default:
      if (name.includes("calendar")) {
        return <Calendar style={iconStyle} className={`text-[var(--google-blue)] ${className}`} />;
      }
      if (name.includes("mail") || name.includes("email")) {
        return <Mail style={iconStyle} className={`text-[var(--google-red)] ${className}`} />;
      }
      if (name.includes("cloud")) {
        return <Cloud style={iconStyle} className={`text-[var(--salesforce)] ${className}`} />;
      }
      if (name.includes("chat") || name.includes("message")) {
        return <MessageSquare style={iconStyle} className={`text-[var(--accent-primary)] ${className}`} />;
      }
      if (name.includes("task") || name.includes("check")) {
        return <CheckSquare style={iconStyle} className={`text-[var(--accent-primary)] ${className}`} />;
      }

      return (
        <div 
          className={`flex items-center justify-center rounded bg-[var(--bg-tertiary)] ${className}`}
          style={iconStyle}
        >
          <span className="text-[10px] text-[var(--text-secondary)] uppercase">
            {name.slice(0, 2)}
          </span>
        </div>
      );
  }
}
