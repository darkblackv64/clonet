"use client";

import { useState } from "react";

import {
  AuthErrorMessage,
  AuthLink,
  AuthNotice,
  AuthShell,
  AuthSubmit,
  LabeledInput,
} from "@/components/auth";
import { getSupabaseClient } from "@/lib/supabase/client";

export default function ForgotPasswordPage() {
  const [email, setEmail] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [sent, setSent] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const handleSubmit = async (event: React.FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    setSubmitting(true);
    setError(null);
    const { error: authError } = await getSupabaseClient().auth.resetPasswordForEmail(email, {
      redirectTo: `${window.location.origin}/auth/callback?next=/reset-password`,
    });
    setSubmitting(false);
    // Rate limits and bad input are worth showing; "no such user" never
    // reaches here (Supabase answers the same either way), so this page
    // can't be used to find out who has an account.
    if (authError) {
      setError(authError.message);
      return;
    }
    setSent(true);
  };

  return (
    <AuthShell onSubmit={handleSubmit} footer={<AuthLink href="/login">Back to sign in</AuthLink>}>
      {sent ? (
        <AuthNotice>
          If an account exists for <strong>{email}</strong>, a reset link is on its way. Open it on this device.
        </AuthNotice>
      ) : (
        <>
          <LabeledInput
            label="Email"
            type="email"
            required
            autoComplete="email"
            placeholder="you@company.com"
            value={email}
            onChange={(event) => setEmail(event.target.value)}
          />
          {error && <AuthErrorMessage message={error} />}
          <AuthSubmit busy={submitting} label="Send reset link" busyLabel="Sending..." />
        </>
      )}
    </AuthShell>
  );
}
