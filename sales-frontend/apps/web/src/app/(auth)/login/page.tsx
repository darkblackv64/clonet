"use client";

import { Suspense, useState } from "react";
import { useRouter, useSearchParams } from "next/navigation";

import {
  AuthErrorMessage,
  AuthLink,
  AuthNotice,
  AuthShell,
  AuthSubmit,
  LabeledInput,
  SIGNUP_ENABLED,
} from "@/components/auth";
import { safeNextPath } from "@/lib/safe-next";
import { getSupabaseClient } from "@/lib/supabase/client";

export default function LoginPage() {
  return (
    <Suspense fallback={null}>
      <LoginForm />
    </Suspense>
  );
}

function LoginForm() {
  const router = useRouter();
  const searchParams = useSearchParams();
  // `next` is user-controlled: only same-site paths, never an outside URL.
  const nextPath = safeNextPath(searchParams.get("next"));
  const passwordUpdated = searchParams.get("reset") === "done";
  const linkFailed = searchParams.get("error") === "link";

  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const handleSubmit = async (event: React.FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    setSubmitting(true);
    setError(null);
    const supabase = getSupabaseClient();
    const { error: authError } = await supabase.auth.signInWithPassword({
      email,
      password,
    });
    setSubmitting(false);
    if (authError) {
      setError(authError.message);
      return;
    }
    router.replace(nextPath);
    router.refresh();
  };

  return (
    <AuthShell
      onSubmit={handleSubmit}
      footer={
        <>
          <AuthLink href="/forgot-password">Forgot your password?</AuthLink>
          {SIGNUP_ENABLED && (
            <span>
              New to Clonet? <AuthLink href="/signup">Create an account</AuthLink>
            </span>
          )}
        </>
      }
    >
      {passwordUpdated && <AuthNotice>Password updated. Sign in with your new password.</AuthNotice>}
      {linkFailed && !error && (
        <AuthErrorMessage message="That link has expired or was already used. Sign in, or request a new one." />
      )}
      <LabeledInput
        label="Email"
        type="email"
        required
        autoComplete="email"
        placeholder="you@company.com"
        value={email}
        onChange={(event) => setEmail(event.target.value)}
      />
      <LabeledInput
        label="Password"
        type="password"
        required
        autoComplete="current-password"
        placeholder="••••••••"
        value={password}
        onChange={(event) => setPassword(event.target.value)}
      />
      {error && <AuthErrorMessage message={error} />}
      <AuthSubmit busy={submitting} label="Sign in" busyLabel="Signing in..." />
    </AuthShell>
  );
}
