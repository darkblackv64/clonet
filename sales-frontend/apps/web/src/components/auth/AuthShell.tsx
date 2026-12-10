"use client";

import Link from "next/link";
import type { FormEvent, ReactNode } from "react";

import { LoginBrand } from "./LoginBrand";

/** Shared layout for the sign-in, sign-up and password pages. */
export function AuthShell({
  onSubmit,
  children,
  footer,
}: {
  onSubmit: (event: FormEvent<HTMLFormElement>) => void;
  children: ReactNode;
  footer?: ReactNode;
}) {
  return (
    <main className="login-shell relative min-h-screen overflow-hidden">
      <div className="login-shell__wash" aria-hidden />
      <div className="login-shell__grid" aria-hidden />
      <div className="login-shell__orb login-shell__orb--a" aria-hidden />
      <div className="login-shell__orb login-shell__orb--b" aria-hidden />

      <div className="relative z-10 mx-auto grid min-h-screen w-full max-w-6xl items-center gap-10 px-6 py-12 lg:grid-cols-2 lg:gap-16 lg:px-10">
        <LoginBrand />

        <div className="flex w-full max-w-sm flex-col gap-4 justify-self-center lg:justify-self-end">
          <form onSubmit={onSubmit} className="flex flex-col gap-4">
            {children}
          </form>
          {footer && (
            <div className="flex flex-col gap-1.5 text-sm text-[var(--text-secondary)]">
              {footer}
            </div>
          )}
        </div>
      </div>
    </main>
  );
}

export function AuthSubmit({ busy, label, busyLabel }: { busy: boolean; label: string; busyLabel: string }) {
  return (
    <button
      type="submit"
      disabled={busy}
      className="mt-2 rounded-lg bg-[var(--accent-primary)] px-4 py-2.5 text-sm font-semibold text-white transition hover:bg-[var(--accent-hover)] active:bg-[var(--accent-active)] disabled:cursor-not-allowed disabled:opacity-50"
    >
      {busy ? busyLabel : label}
    </button>
  );
}

export function AuthLink({ href, children }: { href: string; children: ReactNode }) {
  return (
    <Link href={href} className="font-medium text-[var(--accent-primary)] hover:underline">
      {children}
    </Link>
  );
}

export function AuthNotice({ children }: { children: ReactNode }) {
  return (
    <p className="rounded-md border border-[var(--border-default)] bg-[var(--bg-secondary)] px-3 py-2 text-sm text-[var(--text-secondary)]">
      {children}
    </p>
  );
}

/** Sign-up is shown unless this instance hides it (see SETUP.md: the real switch is in Supabase). */
export const SIGNUP_ENABLED = process.env.NEXT_PUBLIC_DISABLE_SIGNUP !== "true";
