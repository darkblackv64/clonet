"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";

import {
  AuthErrorMessage,
  AuthLink,
  AuthNotice,
  AuthShell,
  AuthSubmit,
  LabeledInput,
  SIGNUP_ENABLED,
} from "@/components/auth";
import { getSupabaseClient } from "@/lib/supabase/client";

const MIN_PASSWORD = 8;

export default function SignupPage() {
  const router = useRouter();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [confirm, setConfirm] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [checkInbox, setCheckInbox] = useState(false);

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
    const { data, error: authError } = await getSupabaseClient().auth.signUp({
      email,
      password,
      options: { emailRedirectTo: `${window.location.origin}/auth/callback?next=/` },
    });
    setSubmitting(false);
    if (authError) {
      setError(authError.message);
      return;
    }
    // With "Confirm email" off in Supabase the session comes back at once;
    // with it on (the default) the user must click the link we just sent.
    if (data.session) {
      router.replace("/");
      router.refresh();
      return;
    }
    setCheckInbox(true);
  };

  if (!SIGNUP_ENABLED) {
    return (
      <AuthShell onSubmit={(e) => e.preventDefault()} footer={<AuthLink href="/login">Back to sign in</AuthLink>}>
        <AuthNotice>Sign-up is turned off on this instance. Ask an admin to invite you.</AuthNotice>
      </AuthShell>
    );
  }

  return (
    <AuthShell
      onSubmit={handleSubmit}
      footer={
        <span>
          Already have an account? <AuthLink href="/login">Sign in</AuthLink>
        </span>
      }
    >
      {checkInbox ? (
        <AuthNotice>
          Check <strong>{email}</strong> for a confirmation link. Open it on this device to finish signing up.
        </AuthNotice>
      ) : (
        <>
          <LabeledInput
            label="Work email"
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
            minLength={MIN_PASSWORD}
            autoComplete="new-password"
            placeholder={`At least ${MIN_PASSWORD} characters`}
            value={password}
            onChange={(event) => setPassword(event.target.value)}
          />
          <LabeledInput
            label="Confirm password"
            type="password"
            required
            autoComplete="new-password"
            value={confirm}
            onChange={(event) => setConfirm(event.target.value)}
          />
          {error && <AuthErrorMessage message={error} />}
          <AuthSubmit busy={submitting} label="Create account" busyLabel="Creating account..." />
        </>
      )}
    </AuthShell>
  );
}
