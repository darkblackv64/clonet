"use client";

import { useEffect, useMemo, useState } from "react";
import { usePathname, useRouter, useSearchParams } from "next/navigation";

import { cn } from "@/lib/utils";

const INTEGRATION_NAMES: Record<string, string> = {
  gmail: "Gmail",
  calendar: "Google Calendar",
  drive: "Google Drive",
  hubspot: "HubSpot",
  notion: "Notion",
  stripe: "Stripe",
  salesforce: "Salesforce",
  slack: "Slack",
};

const AUTO_DISMISS_MS = 4800;

export function IntegrationConnectedCue() {
  const router = useRouter();
  const pathname = usePathname();
  const searchParams = useSearchParams();
  const service = searchParams.get("service");
  const status = searchParams.get("status") || "success";
  const shouldShow = Boolean(service) && pathname === "/" && status !== "error";
  const showKey = shouldShow ? `${service}:${status}` : null;

  const [dismissed, setDismissed] = useState(false);
  const [leaving, setLeaving] = useState(false);
  // Tracks which `showKey` the dismissed/leaving state below belongs to, so a
  // brand-new redirect (e.g. connecting a second integration) re-arms the
  // animation instead of staying dismissed from the previous one. Setting
  // state during render (not in an effect) is the React-endorsed way to
  // reset state in response to a prop/derived-value change.
  const [armedKey, setArmedKey] = useState<string | null>(null);
  if (showKey !== armedKey) {
    setArmedKey(showKey);
    setDismissed(false);
    setLeaving(false);
  }

  const visible = shouldShow && !dismissed;

  const label = useMemo(() => {
    if (!service) return "";
    const name = INTEGRATION_NAMES[service] || service;
    return `${name} connected`;
  }, [service]);

  const letters = useMemo(() => Array.from(label), [label]);

  useEffect(() => {
    if (!visible) return;

    const leaveTimer = window.setTimeout(() => setLeaving(true), AUTO_DISMISS_MS - 700);
    const clearTimer = window.setTimeout(() => {
      setDismissed(true);
      router.replace(pathname || "/");
    }, AUTO_DISMISS_MS);

    return () => {
      window.clearTimeout(leaveTimer);
      window.clearTimeout(clearTimer);
    };
  }, [visible, pathname, router]);

  if (!visible || !label) return null;

  return (
    <p
      className={cn(
        "integration-connected-cue pointer-events-none absolute left-full top-1/2 z-20 ml-2 sm:ml-3 md:ml-4",
        "max-w-[45vw] origin-left select-none whitespace-nowrap md:max-w-none",
        "text-xl font-semibold tracking-tight sm:text-2xl md:text-3xl lg:text-4xl",
        leaving ? "integration-connected-cue--out" : "integration-connected-cue--in"
      )}
      aria-live="polite"
    >
      {letters.map((char, index) => (
        <span
          key={`${char}-${index}`}
          className="integration-connected-cue__char inline-block"
          style={{ animationDelay: `${index * 34}ms` }}
        >
          {char === " " ? "\u00A0" : char}
        </span>
      ))}
    </p>
  );
}
