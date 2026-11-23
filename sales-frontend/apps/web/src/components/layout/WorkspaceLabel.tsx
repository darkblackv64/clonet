"use client";

import { useEffect, useState } from "react";

import { getSupabaseClient } from "@/lib/supabase/client";

// Picked once per load, not per render -- a different phrasing each time
// you open the app is a nice touch, but it must not change mid-session
// (that would look like a bug, not personality).
const TAGLINE_TEMPLATES: ((name: string) => string)[] = [
  (name) => `${name}'s Clonett Workspace`,
  (name) => `${name}'s Workspace`,
  (name) => `Clonett · ${name}`,
  (name) => `${name} @ Clonett`,
  (name) => `${name}'s Clonett`,
  (name) => `Clonett for ${name}`,
  (name) => `${name}'s Deal Desk`,
  (name) => `${name} · Clonett Workspace`,
];

function capitalize(word: string): string {
  return word ? word.charAt(0).toUpperCase() + word.slice(1) : word;
}

function deriveFirstName(user: {
  email?: string | null;
  user_metadata?: Record<string, unknown>;
} | null | undefined): string | null {
  if (!user) return null;
  const fullName = user.user_metadata?.full_name ?? user.user_metadata?.name;
  if (typeof fullName === "string" && fullName.trim()) {
    return capitalize(fullName.trim().split(/\s+/)[0]);
  }
  if (user.email) {
    const localPart = user.email.split("@")[0];
    return capitalize(localPart.split(/[._-]/)[0]);
  }
  return null;
}

export function WorkspaceLabel() {
  const [label, setLabel] = useState("Clonett");

  useEffect(() => {
    let active = true;
    (async () => {
      try {
        const supabase = getSupabaseClient();
        const { data } = await supabase.auth.getUser();
        if (!active) return;
        const name = deriveFirstName(data.user);
        if (!name) return;
        const template =
          TAGLINE_TEMPLATES[Math.floor(Math.random() * TAGLINE_TEMPLATES.length)];
        setLabel(template(name));
      } catch {
        // Keep the "Clonett" fallback already in state.
      }
    })();
    return () => {
      active = false;
    };
  }, []);

  return (
    <span className="font-semibold text-[15px] text-[var(--text-primary)] tracking-tight truncate">
      {label}
    </span>
  );
}
