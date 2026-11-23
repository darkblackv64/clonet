"use client";

import { Suspense, useEffect } from "react";
import { useRouter, useSearchParams } from "next/navigation";

function IntegrationSuccessRedirect() {
  const router = useRouter();
  const searchParams = useSearchParams();
  // True when this OAuth callback landed in the popup window
  // IntegrationConnectPopup opened (not a normal full-page redirect from
  // Settings → Connections). That popup polls connection status itself, so
  // all this window needs to do is get out of the way.
  const isPopup =
    typeof window !== "undefined" && window.opener != null && window.opener !== window;

  useEffect(() => {
    if (isPopup) {
      const timer = setTimeout(() => window.close(), 600);
      return () => clearTimeout(timer);
    }
    const params = new URLSearchParams(searchParams.toString());
    const query = params.toString();
    router.replace(query ? `/?${query}` : "/");
  }, [router, searchParams, isPopup]);

  return (
    <main className="flex min-h-screen items-center justify-center bg-[var(--bg-primary)]">
      <p className="text-sm text-[var(--text-secondary)]">
        {isPopup ? "Connected — you can close this window." : "Redirecting…"}
      </p>
    </main>
  );
}

export default function IntegrationSuccessPage() {
  return (
    <Suspense
      fallback={
        <main className="flex min-h-screen items-center justify-center bg-[var(--bg-primary)]">
          <p className="text-sm text-[var(--text-secondary)]">Redirecting…</p>
        </main>
      }
    >
      <IntegrationSuccessRedirect />
    </Suspense>
  );
}
