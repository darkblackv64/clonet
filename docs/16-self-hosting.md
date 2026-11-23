# 16 — Self-hosting

How to run your own Clonett instance. Written from the code and CI setup; the production-deploy section is **not tested end to end** and says so.

**Legend:** RLS = Postgres row-level security (per-row rules in the database; the API connects as `postgres`, which bypasses them, so they only protect direct Supabase access). JWT = signed login token. JWKS = the public keys used to verify a JWT. OAuth app = the client id/secret you register with Google, HubSpot, etc.

## What you need

| Piece | Why | Notes |
|---|---|---|
| Postgres 15+ with Supabase's `auth` schema | Data + login | Easiest: a free [Supabase](https://supabase.com) project. Plain Postgres works only with the stand-ins in `webserver/scripts/setup_test_db.sh` (tests, not production). |
| OpenRouter API key | All LLM calls | Model set by `OPENROUTER_MODEL`. Use a paid model; free ones rate-limit. |
| A host for the API | FastAPI app | Any host that runs Python 3.11+. |
| A host for the UI | Next.js app | Vercel, Node server, etc. |

Optional: Tavily (web research), ZeroBounce (email verification; a free syntax + MX check is the fallback), ElevenLabs (voice input), and the OAuth apps below.

## 1. Database

1. Create a Supabase project. Copy **Project URL** → `SUPABASE_URL`, and the **session pooler** connection string → `DATABASE_URL` (use the `postgresql+asyncpg://` prefix).
2. Apply every file in `webserver/migrations/` **in numeric order** (SQL editor, `psql`, or the Supabase CLI). The sequence goes `005` → `007`: there is no `006`, and that is expected (it never existed in git history).
3. Migration `008_row_level_security_policies.sql` adds row-level policies. The API itself bypasses them (it connects as `postgres`) and enforces access in code, so these are defense in depth for any direct Supabase access. Apply it anyway; never expose the Supabase service key or give browsers direct table access without reviewing them.

## 2. Backend

```bash
cd webserver
cp .env.example .env     # set DATABASE_URL, SUPABASE_URL, OPENROUTER_API_KEY, FRONTEND_URL
uv sync
uv run uvicorn main:app --host 0.0.0.0 --port 8000
```

- Login tokens are verified against `SUPABASE_URL/auth/v1/.well-known/jwks.json`. `SUPABASE_JWT_SECRET` is only for legacy HS256 tokens.
- Background jobs (reply sync, follow-up drafting, stale-deal checks) run **inside the API process** on a timer. Each run takes a Postgres advisory lock (`services/job_lock.py`), so with several replicas only one runs a given job at a time. This needs `DATABASE_URL` to use the direct or session-pooler connection (port 5432), not Supabase's transaction pooler (6543).
- Per-user rate limits (`services/rate_limit.py`) are in memory per process, so with several replicas the effective limit is multiplied.
- Generate `CREDENTIALS_ENCRYPTION_KEY` **before** users connect accounts (command in `.env.example`). If you already have rows, run `uv run python scripts/encrypt_existing_credentials.py` once. Losing the key makes stored tokens unreadable; users would have to reconnect.
- Health check: `GET /api/v1/health`.

## 3. First user

The app has a password login page and **no sign-up page**. Create each user in the Supabase dashboard: *Authentication → Users → Add user* (email + password, tick *Auto confirm user*). On first login the API creates that user's "Personal workspace" automatically. Teammates join through invite links (Settings → Team).

## 4. App

```bash
cd sales-frontend/apps/web
cp .env.example .env.local   # NEXT_PUBLIC_API_URL, NEXT_PUBLIC_SUPABASE_URL, NEXT_PUBLIC_SUPABASE_ANON_KEY
pnpm install && pnpm build && pnpm start
```

Only the Supabase **anon** key belongs here. The service key stays on the server.

## 5. OAuth apps (all optional)

Register an app with each provider you want and set its redirect URI to your **API** host:

| Provider | Variables | Redirect URI |
|---|---|---|
| Google (Gmail, Calendar, Drive) | `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`, `GOOGLE_REDIRECT_URI_BASE` (default `http://localhost:8000/api/v1/auth`) | `<base>/gmail/callback`, `<base>/calendar/callback`, `<base>/drive/callback` |
| HubSpot | `HUBSPOT_CLIENT_ID`, `HUBSPOT_CLIENT_SECRET`, `HUBSPOT_REDIRECT_URI` | `<api>/api/v1/auth/hubspot/callback` |
| Salesforce | `SALESFORCE_CLIENT_ID`, `SALESFORCE_CLIENT_SECRET`, `SALESFORCE_REDIRECT_URI` | `<api>/api/v1/auth/salesforce/callback` |
| Notion | `NOTION_CLIENT_ID`, `NOTION_CLIENT_SECRET`, `NOTION_REDIRECT_URI` | `<api>/api/v1/auth/notion/callback` |
| Slack | `SLACK_CLIENT_ID`, `SLACK_CLIENT_SECRET`, `SLACK_REDIRECT_URI`, `SLACK_APP_TOKEN` | `<api>/api/v1/auth/slack/callback` |
| Stripe | none (users paste a restricted key in the UI) | n/a |

HubSpot scopes: `crm.objects.{contacts,deals,companies}.{read,write}`. Slack message search needs a **user** token (`xoxp-`); the listener needs a Socket Mode app token.

**Google gotcha:** an OAuth app left in *Testing* mode gets refresh tokens that expire after 7 days, so Gmail silently disconnects. Move it to *Production* (sensitive Gmail scopes may need Google verification). Details in doc 15, section 6.

## 6. Sending safely

- Connect a **secondary domain** mailbox, not your primary one. Clonett sends from whichever Gmail account the user connects and does not yet enforce this (see [ROADMAP.md](../ROADMAP.md)).
- Keep `OUTREACH_DAILY_SEND_CAP` low while a new mailbox warms up (there is no automatic warm-up ramp yet).
- Setup and weekly metrics for a pilot: [13-pilot-onboarding-checklist.md](13-pilot-onboarding-checklist.md).

## 7. Production hardening checklist (not exhaustive)

- [ ] Set `FRONTEND_URL` (or `CORS_ALLOW_ORIGINS`) to your UI origin. The default allows only that plus `localhost:3000`.
- [ ] Set `CREDENTIALS_ENCRYPTION_KEY` and `REQUIRE_CREDENTIALS_ENCRYPTION=true`; keep the key out of database backups.
- [ ] Terminate TLS in front of the API; set `FRONTEND_URL` and every redirect URI to `https://` URLs.
- [ ] Store secrets in your host's secret manager, not in files.
- [ ] Back up Postgres; OAuth tokens live in the `integration_credentials` table (encrypted when the key is set), so still treat backups as sensitive.
- [ ] Review the privacy and terms pages in `clonet-landing/app/` before using them for your own service; they describe the original operator.
