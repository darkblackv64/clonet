"use client";

import { useParams, useRouter } from "next/navigation";
import { useState } from "react";

import { MainContent } from "@/components/layout";
import { ErrorBanner } from "@/components/ui/ErrorBanner";
import { Button } from "@/components/ui/button";
import { apiClient } from "@/lib/api-client";

export default function JoinTeamPage() {
  const router = useRouter();
  const params = useParams<{ token: string }>();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const join = async () => {
    setBusy(true);
    setError(null);
    try {
      await apiClient.org.acceptInvite(params.token);
      router.replace("/settings/account/team");
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not join the team.");
      setBusy(false);
    }
  };

  return (
    <MainContent>
      <h1 className="text-2xl font-semibold text-[var(--text-primary)]">
        Join a team
      </h1>
      <p className="mt-2 mb-6 max-w-[560px] text-sm text-[var(--text-secondary)]">
        You were invited to a team on Clonett. Joining moves your existing
        Projects into the team, and the team&apos;s admins will be able to see
        them. Your connected accounts stay private to you.
      </p>
      {error && <ErrorBanner message={error} className="mb-4" />}
      <Button onClick={() => void join()} disabled={busy}>
        {busy ? "Joining…" : "Join team"}
      </Button>
    </MainContent>
  );
}
