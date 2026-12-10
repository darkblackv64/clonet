/**
 * Where to go after signing in or following an email link. `next` comes from
 * the URL, so it is attacker-controlled: allow only same-site paths. An
 * absolute URL, `//host` or `/\host` would send the user to another site.
 */
export function safeNextPath(next: string | null | undefined): string {
  if (!next || !next.startsWith("/") || next.startsWith("//") || next.startsWith("/\\")) return "/";
  return next;
}
