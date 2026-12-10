import { createServerClient, type CookieMethodsServer } from "@supabase/ssr";
import type { SupabaseClient } from "@supabase/supabase-js";

/**
 * Supabase client for server code (the auth proxy and route handlers).
 *
 * `SUPABASE_INTERNAL_URL` is for containers: the browser reaches auth at
 * NEXT_PUBLIC_SUPABASE_URL (e.g. http://localhost:54321), but inside the web
 * container "localhost" is the container itself. We keep the public URL as
 * the client's URL, because the session cookie's name is derived from it
 * and must match what the browser wrote, and only rewrite where requests go.
 */
export function createSupabaseServerClient(cookies: CookieMethodsServer): SupabaseClient | null {
  const url = process.env.NEXT_PUBLIC_SUPABASE_URL;
  const anonKey = process.env.NEXT_PUBLIC_SUPABASE_ANON_KEY;
  if (!url || !anonKey) return null;

  const internal = process.env.SUPABASE_INTERNAL_URL?.replace(/\/$/, "");
  const publicOrigin = new URL(url).origin;
  const rewrite: typeof fetch = (input, init) => {
    const target = typeof input === "string" ? input : input instanceof URL ? input.href : input.url;
    if (internal && target.startsWith(publicOrigin)) {
      return fetch(internal + target.slice(publicOrigin.length), init);
    }
    return fetch(input, init);
  };

  return createServerClient(url, anonKey, {
    cookies,
    global: internal ? { fetch: rewrite } : undefined,
  });
}
