# Security Policy

Clonett handles OAuth tokens for email, calendar and CRM accounts and drafts outbound email, so security reports matter.

## Reporting a vulnerability

**Do not open a public issue.** Use either:

1. GitHub: *Security → Report a vulnerability* on this repository (private advisory), or
2. Email `hello@clonet.app` with the subject `SECURITY`.

Include what you found, steps to reproduce, and the affected file or endpoint. We aim to acknowledge within 3 business days and to give a fix timeline within 10. Please allow time to fix before public disclosure.

## In scope

- Authentication or authorization bypass (one user reading or acting on another user's or team's data).
- Anything that sends email or writes to a connected tool **without human approval**.
- Leakage of OAuth tokens, API keys or personal data in logs, responses or the browser.
- Prompt-injection paths that make the agent act on instructions hidden in lead data, emails or web pages.

## Out of scope

Findings that need a compromised device, social engineering, or denial of service through volume alone.

## Handling secrets if you self-host

- Keep every `.env` out of version control. Only `*.env.example` files are committed.
- The Supabase **service key** is a server secret. It must never appear in a `NEXT_PUBLIC_*` variable.
- If a key is ever committed, treat it as leaked: rotate it first, then remove it from history.
- Set `CREDENTIALS_ENCRYPTION_KEY` so OAuth tokens and client secrets are encrypted in the database (Fernet). Add `REQUIRE_CREDENTIALS_ENCRYPTION=true` to refuse plain-text storage. Keep the key outside the database and its backups. Existing rows: `uv run python scripts/encrypt_existing_credentials.py`.
- Set `FRONTEND_URL` (or `CORS_ALLOW_ORIGINS`) to your real UI origin. The API only accepts browser calls from those origins; never set `*` on a public instance.

## Built-in protections and their limits

| Protection | Limit to know about |
|---|---|
| Per-user rate limits on chat, lead import/verify/enrich/draft, invites, voice (`services/rate_limit.py`) | In memory per process: N replicas allow up to N times the limit; resets on restart. Use a gateway for a hard global limit. |
| Token encryption at rest (`integrations/token_crypto.py`) | Protects a leaked database or backup, not a compromised API server, which holds the key and decrypts into memory. |
| CORS allowlist (`config.py`) | Only governs browsers; it does not stop non-browser clients, which still need a valid login token. |
| One-replica background jobs (`services/job_lock.py`, Postgres advisory locks) | Needs a session-level database connection (port 5432), not a transaction pooler. |
