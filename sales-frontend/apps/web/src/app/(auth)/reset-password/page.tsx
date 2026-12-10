"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";

import {
  AuthErrorMessage,
  AuthLink,
  AuthShell,
  AuthSubmit,
  LabeledInput,
} from "@/components/auth";
import { getSupabaseClient } from "@/lib/supabase/client";

const MIN_PASSWORD = 8;

/** Reached from the reset email via /auth/callback, which signs the user in first. */
export default function ResetPasswordPage() {
  const router = useRouter();
  const [password, setPassword] = useState("");
  const [confirm, setConfirm] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const handleSubmit = async (event: React.FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    setError(null);
    if (password.length < MIN_PASSWORD) {
      setError(`Use at least ${MIN_PASSWORD} characters.`);
      return;
    }
    if (password !== confirm) {
      setError("The two passwords don't match.");
      return;
    }
    setSubmitting(true);
    const supabase = getSupabaseClient();
    const { error: authError } = await supabase.auth.updateUser({ password });
    if (authError) {
      setSubmitting(false);
      setError(authError.message);
      return;
    }
    // Sign out so the new password is proven once, on the sign-in page.
    await supabase.auth.signOut();
    router.replace("/login?reset=done");
  };

  return (
    <AuthShell onSubmit={handleSubmit} footer={<AuthLink href="/login">Back to sign in</AuthLink>}>
      <LabeledInput
        label="New password"
        type="password"
        required
        minLength={MIN_PASSWORD}
        autoComplete="new-password"
        placeholder={`At least ${MIN_PASSWORD} characters`}
        value={password}
        onChange={(event) => setPassword(event.target.value)}
      />
      <LabeledInput
        label="Confirm new password"
        type="password"
        required
        autoComplete="new-password"
        value={confirm}
        onChange={(event) => setConfirm(event.target.value)}
      />
      {error && <AuthErrorMessage message={error} />}
      <AuthSubmit busy={submitting} label="Set new password" busyLabel="Saving..." />
    </AuthShell>
  );
}
