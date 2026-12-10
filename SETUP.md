# SETUP.md: configure Clonet

This guide covers every setting Clonet reads: what it does, whether you need it, where to get it, and how to check it works. It's written to be followed by an **AI coding agent (for example Claude Code) helping a person**, and works just as well for a person on their own.

> **To a person:** open Claude Code in this repo and say *"Read SETUP.md and help me configure Clonet."*
>
> **To the agent:** follow [Part 1](#part-1-rules-for-the-agent) exactly, then work through Parts 2–6 in order.

**Legend:** OAuth = the "Log in with X" permission flow; a *client ID* and *client secret* identify your app to the provider. Redirect URI = the address the provider sends the user back to after they approve. JWT = signed login token. JWKS = the public keys used to check a JWT. MX = a domain's mail-server DNS record. RLS = Postgres row-level security. `<api>` = the backend's public URL (`http://localhost:8000` locally).

---

## Contents

- [Part 1: Rules for the agent](#part-1-rules-for-the-agent)
- [Part 2: The three config files](#part-2-the-three-config-files)
- [Part 3: Minimum setup (boots the app)](#part-3-minimum-setup-boots-the-app)
- [Part 4: Recommended (security and research)](#part-4-recommended-security-and-research)
- [Part 5: Integrations (all optional)](#part-5-integrations-all-optional)
- [Part 6: Tuning (optional, defaults shown)](#part-6-tuning-optional-defaults-shown)
- [Part 7: Verify the whole setup](#part-7-verify-the-whole-setup)
- [Appendix: every variable in one table](#appendix-every-variable-in-one-table)

---

## Part 1: Rules for the agent

1. **Never commit a filled config file.** `webserver/.env`, `sales-frontend/apps/web/.env.local` and `clonet-landing/.env` are in `.gitignore`. Confirm this with `git check-ignore -v <file>` before writing secrets. Never `git add -f` them.
2. **Never echo a secret back.** Don't print keys in chat, logs, commit messages or command lines that end up in shell history. To show that a value is set, print only its length or first 4 characters.
3. **Ask for one group at a time** (Part 3, then 4, then each integration in 5). Say what the value is for and the exact clicks to find it. Accept "skip" for anything optional.
4. **Write values with a file edit, not `echo KEY=value >> .env`.** Start from the `.env.example` next to each file, so the comments stay.
5. **Generate secrets locally.** `CREDENTIALS_ENCRYPTION_KEY` is created with a command (Part 4), never invented and never sent to an external service.
6. **Browser files hold no secrets.** Every `NEXT_PUBLIC_*` value is shipped to the browser. Only the Supabase **anon / publishable** key goes there. If the person pastes a Supabase **service_role / secret** key, refuse to put it in any `NEXT_PUBLIC_*` variable and tell them why.
7. **Check each group before moving on**, using the check listed under it.
8. **Don't change code to make the setup pass.** If a check fails, report the exact error to the person. Safety settings (send cap, approvals) are not obstacles to work around.
9. **Ask before running migrations against a database that already has data.** Migrations are meant for an empty or Clonet-only database.

## Part 2: The three config files

| File | Used by | Start from | Holds secrets? |
|---|---|---|---|
| `webserver/.env` | The API (FastAPI) | `webserver/.env.example` | **Yes** (server only) |
| `sales-frontend/apps/web/.env.local` | The app (Next.js) | `sales-frontend/apps/web/.env.example` | **No**: everything is public |
| `clonet-landing/.env` | Marketing site (optional) | `clonet-landing/.env.example` | No |

```bash
cp webserver/.env.example webserver/.env
cp sales-frontend/apps/web/.env.example sales-frontend/apps/web/.env.local
git check-ignore -v webserver/.env sales-frontend/apps/web/.env.local   # both must print an ignore rule
```

Settings are read once at startup. **Restart the API or the app after changing them.**

## Part 3: Minimum setup (boots the app)

You need a free **Supabase** project (database and login) and an **OpenRouter** key (the LLM).

### 3.1 Supabase project

Create one at <https://supabase.com/dashboard> → *New project*. Keep the database password you choose: it goes into `DATABASE_URL`.

| Variable | File | Required | Where to get it | Format |
|---|---|---|---|---|
| `DATABASE_URL` | `webserver/.env` | **Yes** | Supabase → **Connect** (top bar) → *Session pooler* (port **5432**). Replace `[YOUR-PASSWORD]`. | `postgresql+asyncpg://postgres.<ref>:<password>@<host>:5432/postgres` |
| `SUPABASE_URL` | `webserver/.env` | **Yes** | Supabase → Project Settings → API → *Project URL* | `https://<ref>.supabase.co` |
| `NEXT_PUBLIC_SUPABASE_URL` | `.env.local` | **Yes** | Same value as `SUPABASE_URL` | `https://<ref>.supabase.co` |
| `NEXT_PUBLIC_SUPABASE_ANON_KEY` | `.env.local` | **Yes** | Supabase → Project Settings → API Keys → the **anon** (legacy) or **publishable** (`sb_publishable_…`) key | Long string; safe in the browser |
| `SUPABASE_JWT_SECRET` | `webserver/.env` | Only for old projects | Supabase → Project Settings → JWT Keys → *Legacy JWT secret*. Needed only if login fails with *"Token is HS256 but SUPABASE_JWT_SECRET is not configured"*. | String |

Watch out for these:
- **The prefix must be `postgresql+asyncpg://`.** Supabase shows `postgresql://`; change it.
- **Use port 5432 (session pooler or direct), not 6543 (transaction pooler).** Background jobs take session-level locks, and these break on the transaction pooler.
- **If the password contains `@`, `:`, `/` or `#`,** percent-encode it (`@` → `%40`).
- `SUPABASE_URL` is the **HTTPS** API address, not a database string.
- The API checks login tokens against `<SUPABASE_URL>/auth/v1/.well-known/jwks.json` (ES256/RS256). That's why most projects don't need `SUPABASE_JWT_SECRET`.

**Apply the database schema.** Run every file in `webserver/migrations/`, in numeric order. There is no `006`; that's expected.

```bash
# with psql installed (use the same connection string WITHOUT "+asyncpg"):
for f in webserver/migrations/*.sql; do psql "postgresql://postgres.<ref>:<password>@<host>:5432/postgres" -v ON_ERROR_STOP=1 -f "$f" || break; done
```

You can also paste each file into Supabase → SQL Editor, in order.

**Check:** `psql "<url without +asyncpg>" -c "select count(*) from leads;"` returns `0`.

### 3.2 OpenRouter (LLM)

| Variable | File | Required | Where to get it | Format |
|---|---|---|---|---|
| `OPENROUTER_API_KEY` | `webserver/.env` | **Yes** for chat, research and drafting | <https://openrouter.ai/keys> → *Create key*. Add credit; free models rate-limit. | `sk-or-v1-…` |
| `OPENROUTER_MODEL` | `webserver/.env` | No | Any model id from <https://openrouter.ai/models> | Default `anthropic/claude-haiku-4.5` |
| `LLM_MAX_TOKENS` | `webserver/.env` | No | Output cap per call. Lower it if you see HTTP 402 on a low-credit key. | Default `4096` |

**Check:** `curl -s https://openrouter.ai/api/v1/key -H "Authorization: Bearer $OPENROUTER_API_KEY"` returns JSON with your key's limits, not an error. Load the key from the file; don't paste it into the command.

### 3.3 Connect the app and the API

| Variable | File | Required | Value |
|---|---|---|---|
| `NEXT_PUBLIC_API_URL` | `.env.local` | **Yes** | `<api>`, e.g. `http://localhost:8000` |
| `FRONTEND_URL` | `webserver/.env` | **Yes** in production | Where the app runs, e.g. `http://localhost:3000`. Used for OAuth return links and as the allowed browser origin (CORS). |
| `NEXT_PUBLIC_SITE_URL` | `.env.local` | No | Public URL of the app (page metadata) |
| `PORT` | `webserver/.env` | No | Default `8000` |

### 3.4 Start and create the first user

```bash
cd webserver && uv sync && uv run uvicorn main:app --reload --port 8000
cd sales-frontend/apps/web && pnpm install && pnpm dev
```

Open <http://localhost:3000/signup> and create the first account. (Or in Supabase → Authentication → Users → *Add user*, with **Auto confirm user** ticked.)

#### Sign-up and password reset

The app has sign-up, "forgot password" and reset pages. Email links land on `/auth/callback`. Settings live in **Supabase → Authentication**:

| Setting | Where | What to set |
|---|---|---|
| Allowed redirect URLs | URL Configuration → *Redirect URLs* | Add `<app>/auth/callback` (e.g. `http://localhost:3000/auth/callback`), or email links fail. Set *Site URL* to `<app>`. |
| Who can sign up | Sign In / Providers → *Allow new users to sign up* | **This is the real switch.** Supabase's public API accepts sign-ups whenever it is on, whether or not the app shows the page. Turn it off for a private instance and add people by invitation or by hand. |
| Confirm email | Sign In / Providers → Email → *Confirm email* | On (default): new users must click a link first. Off: they are signed in at once. |
| Hide the sign-up page | `.env.local`: `NEXT_PUBLIC_DISABLE_SIGNUP=true` | Cosmetic only: hides the link and page. Pair it with turning sign-ups off above. |

Supabase's built-in email sender is rate-limited and meant for testing; for real users set *SMTP Settings* to your own provider.

**Check:**
- `curl -s http://localhost:8000/api/v1/health` returns `"status":"healthy"`. This only shows that the API process is up; it does **not** test the database. Signing in and opening the Backlog does.
- At <http://localhost:3000>, signing in shows the app. Integrations show *Not connected*, which is expected.

## Part 4: Recommended (security and research)

| Variable | File | Required | What it does / how to get it |
|---|---|---|---|
| `CREDENTIALS_ENCRYPTION_KEY` | `webserver/.env` | **Strongly recommended; required in production** | Encrypts OAuth tokens and client secrets in the database. Generate it locally: `cd webserver && uv run python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"`. **Set it before anyone connects an account.** If you lose it, stored tokens can't be read and users must reconnect. Back it up somewhere other than the database backups. |
| `REQUIRE_CREDENTIALS_ENCRYPTION` | `webserver/.env` | Production | `true` = refuse to store tokens unencrypted if the key is missing. |
| `CORS_ALLOW_ORIGINS` | `webserver/.env` | When the app is on another domain | Comma-separated extra browser origins, e.g. `https://app.example.com`. |
| `TAVILY_API_KEY` | `webserver/.env` | Recommended | Web research for lead enrichment and the assistant. <https://app.tavily.com> → API keys (`tvly-…`). Without it, enrichment and research fail. |
| `ZEROBOUNCE_API_KEY` | `webserver/.env` | No | Paid email verification. Without it, a free format + mail-server (MX) check is used. <https://www.zerobounce.net> → API. |
| `ELEVENLABS_API_KEY` | `webserver/.env` | No | Speech-to-text for voice input in chat. <https://elevenlabs.io> → API keys. |
| `RATE_LIMIT_DISABLED` | `webserver/.env` | No | `true` only for local load tests. Keep per-user rate limits on otherwise. |

**Rotating the encryption key:** set `CREDENTIALS_ENCRYPTION_KEY=<new>,<old>`, restart, run `uv run python scripts/encrypt_existing_credentials.py`, then remove `<old>`.

## Part 5: Integrations (all optional)

Each one shows *Not connected* until configured. Users connect their own accounts from **Settings → Connections**. You register **one OAuth app per provider** for the whole instance, then set its redirect URI to the **API** address (not the app's).

The redirect URI pattern is `<api>/api/v1/auth/<provider>/callback`. In production every URI must be `https://`, and it must match the provider's setting **exactly**.

### Google: Gmail, Calendar, Drive (needed to send email)

1. <https://console.cloud.google.com> → create a project → **APIs & Services → Library** → enable **Gmail API**, **Google Calendar API** and **Google Drive API**.
2. **OAuth consent screen**: External, add your email as a test user. Clonet requests these scopes: `https://mail.google.com/`, `https://www.googleapis.com/auth/calendar` and `https://www.googleapis.com/auth/drive`.
3. **Credentials → Create credentials → OAuth client ID → Web application.** Add all three redirect URIs:
   - `<api>/api/v1/auth/gmail/callback`
   - `<api>/api/v1/auth/calendar/callback`
   - `<api>/api/v1/auth/drive/callback`

| Variable | Value |
|---|---|
| `GOOGLE_CLIENT_ID` | `…apps.googleusercontent.com` |
| `GOOGLE_CLIENT_SECRET` | `GOCSPX-…` |
| `GOOGLE_REDIRECT_URI_BASE` | `<api>/api/v1/auth` (default `http://localhost:8000/api/v1/auth`) |

> **The most common problem:** while the consent screen is in **Testing** mode, Google refresh tokens expire after **7 days**, and Gmail silently disconnects. Publish the app to **Production** for real use. The sensitive Gmail scope may need Google's verification.

**Safety:** connect a mailbox on a **secondary sending domain**, not your main company domain. Clonet doesn't enforce this yet.

### HubSpot

<https://developers.hubspot.com> → create an app (or a *Legacy public app*) → Auth tab.

- Scopes: `crm.objects.contacts.read`, `crm.objects.contacts.write`, `crm.objects.deals.read`, `crm.objects.deals.write`, `crm.objects.companies.read`, `crm.objects.companies.write`
- Redirect URI: `<api>/api/v1/auth/hubspot/callback`

| Variable | Value |
|---|---|
| `HUBSPOT_CLIENT_ID`, `HUBSPOT_CLIENT_SECRET` | From the app's Auth tab |
| `HUBSPOT_REDIRECT_URI` | `<api>/api/v1/auth/hubspot/callback` |

### Salesforce

Setup → **App Manager → New Connected App** (or *External Client App*). Enable OAuth.

- Scopes: `api`, `refresh_token`, `offline_access`
- Callback URL: `<api>/api/v1/auth/salesforce/callback`
- **PKCE** is used, so leave "Require PKCE" allowed.

New apps can take up to 10 minutes to start working.

| Variable | Value |
|---|---|
| `SALESFORCE_CLIENT_ID` | Consumer Key |
| `SALESFORCE_CLIENT_SECRET` | Consumer Secret |
| `SALESFORCE_REDIRECT_URI` | `<api>/api/v1/auth/salesforce/callback` |

### Notion

<https://www.notion.so/profile/integrations> → *New integration* → type **Public** (OAuth). Set the redirect URI to `<api>/api/v1/auth/notion/callback`.

| Variable | Value |
|---|---|
| `NOTION_CLIENT_ID`, `NOTION_CLIENT_SECRET` | OAuth client ID and secret |
| `NOTION_REDIRECT_URI` | `<api>/api/v1/auth/notion/callback` |

### Slack

<https://api.slack.com/apps> → *Create New App* → From scratch.

- **OAuth & Permissions:**
  - redirect URL: `<api>/api/v1/auth/slack/callback`
  - **User token scopes:** `search:read.public`, `search:read.private`, `search:read.im`, `search:read.mpim`, `search:read.users`, `users:read`
  - **Bot token scopes:** `team:read`, `chat:write`, `channels:read`, `channels:join`, `app_mentions:read`, `channels:history`
- **Socket Mode** (for the `@Clonet` mention listener): turn it on, then create an **app-level token** with the `connections:write` scope. Under *Event Subscriptions*, subscribe the bot to `app_mention`, and to `message.channels` so people can keep talking in a thread without @-mentioning again.

| Variable | Value |
|---|---|
| `SLACK_CLIENT_ID`, `SLACK_CLIENT_SECRET` | Basic Information → App Credentials |
| `SLACK_REDIRECT_URI` | `<api>/api/v1/auth/slack/callback` |
| `SLACK_APP_TOKEN` | `xapp-…` (only for the mention listener) |

### Stripe

Nothing to configure on the server. Each user pastes their own Stripe key in Settings → Connections. Recommend a **restricted** key (`rk_…`) with read access only: Clonet only reads customers and payments, and a full secret key (`sk_…`) is also accepted but grants far more than it needs.

### Check (any integration)

Restart the API, open Settings → Connections, click **Connect**, approve, and you should land back on a success page. In chat, ask something that needs the tool (*"what's on my calendar tomorrow?"*). Errors like `redirect_uri_mismatch` mean the URI in the provider doesn't match the variable exactly (check `http` vs `https`, the port and any trailing slash).

## Part 6: Tuning (optional, defaults shown)

| Variable | File | Default | What it does |
|---|---|---|---|
| `OUTREACH_DAILY_SEND_CAP` | `webserver/.env` | `30` | Max outreach emails per user per rolling 24 h. Keep it low while a new mailbox warms up. `0` disables it (not recommended). |
| `FOLLOWUP_AFTER_DAYS` | `webserver/.env` | `3` | Days of silence before a follow-up is drafted |
| `MAX_FOLLOWUPS_PER_LEAD` | `webserver/.env` | `2` | Follow-ups per lead, ever |
| `MAX_FOLLOWUP_DRAFTS_PER_USER_PER_RUN` | `webserver/.env` | `10` | Follow-up drafts created per user per hourly run |
| `LANGSMITH_TRACING`, `LANGSMITH_API_KEY`, `LANGSMITH_PROJECT` | `webserver/.env` | off | Optional LLM tracing in LangSmith. Traces contain email and CRM content, so treat that account as sensitive. |

Marketing site only (`clonet-landing/.env`): `NEXT_PUBLIC_SITE_URL` (its public URL) and `NEXT_PUBLIC_BOOK_DEMO_URL` (the "Book a demo" link; it falls back to a `mailto:`).

## Part 7: Verify the whole setup

Run these in order. An agent should report each result to the person.

| # | Check | Expected |
|---|---|---|
| 1 | `git status --short` | No `.env` or `.env.local` listed |
| 2 | `curl -s http://localhost:8000/api/v1/health` | `"status":"healthy"` (the API is up; the database isn't tested here) |
| 3 | Sign in at <http://localhost:3000> | The app loads, with your name in the sidebar |
| 4 | Backlog → import `docs/sample-backlog.csv` → **Verify** | Duplicates and bad rows are skipped. The `example.*` rows become `invalid_email` **on purpose**: reserved domains accept no mail. To test a real send, use an address you own. |
| 5 | Chat: *"who should I contact this week?"* | An answer from your backlog (proves OpenRouter works) |
| 6 | With Google connected: draft and **Confirm** one email to yourself | It arrives, and the lead shows `sent` |

**Troubleshooting:**

| Symptom | Likely cause |
|---|---|
| API won't start: `DATABASE_URL` / asyncpg error | Missing the `+asyncpg` prefix, or the password isn't percent-encoded |
| Background-job errors about locks | `DATABASE_URL` uses port 6543; switch to 5432 |
| Every request returns 401 | `SUPABASE_URL` is wrong, or the project uses HS256 and needs `SUPABASE_JWT_SECRET` |
| Browser request fails but `curl` works | CORS: set `FRONTEND_URL` / `CORS_ALLOW_ORIGINS` to the app's exact origin |
| Chat returns HTTP 402 | Out of OpenRouter credit, or `LLM_MAX_TOKENS` is too high for the balance |
| All integrations show "not connected" after a deploy | `CREDENTIALS_ENCRYPTION_KEY` is missing or changed. Restore the old key. |
| Gmail disconnects after about a week | The Google consent screen is still in Testing mode |

More in [docs/15, section 13](docs/15-developer-usage-knowledge.md#13-debugging-checklist) and [docs/16-self-hosting.md](docs/16-self-hosting.md).

## Appendix: every variable in one table

**R** = required to boot, **P** = required in production, **O** = optional. All are in `webserver/.env` unless marked.

| Variable | Need | Secret? | Group |
|---|---|---|---|
| `DATABASE_URL` | R | Yes | Core |
| `SUPABASE_URL` | R | No | Core |
| `SUPABASE_JWT_SECRET` | O (legacy projects) | Yes | Core |
| `OPENROUTER_API_KEY` | R | Yes | LLM |
| `OPENROUTER_MODEL` | O | No | LLM |
| `LLM_MAX_TOKENS` | O | No | LLM |
| `PORT` | O | No | Server |
| `FRONTEND_URL` | P | No | Server |
| `CORS_ALLOW_ORIGINS` | O | No | Security |
| `CREDENTIALS_ENCRYPTION_KEY` | P | **Yes** | Security |
| `REQUIRE_CREDENTIALS_ENCRYPTION` | P | No | Security |
| `RATE_LIMIT_DISABLED` | O | No | Security |
| `TAVILY_API_KEY` | O (recommended) | Yes | Research |
| `ZEROBOUNCE_API_KEY` | O | Yes | Research |
| `ELEVENLABS_API_KEY` | O | Yes | Voice |
| `GOOGLE_CLIENT_ID` / `_SECRET` / `GOOGLE_REDIRECT_URI_BASE` | O | Secret: yes | Google |
| `HUBSPOT_CLIENT_ID` / `_SECRET` / `_REDIRECT_URI` | O | Secret: yes | HubSpot |
| `SALESFORCE_CLIENT_ID` / `_SECRET` / `_REDIRECT_URI` | O | Secret: yes | Salesforce |
| `NOTION_CLIENT_ID` / `_SECRET` / `_REDIRECT_URI` | O | Secret: yes | Notion |
| `SLACK_CLIENT_ID` / `_SECRET` / `_REDIRECT_URI` / `SLACK_APP_TOKEN` | O | Secret and token: yes | Slack |
| `OUTREACH_DAILY_SEND_CAP`, `FOLLOWUP_AFTER_DAYS`, `MAX_FOLLOWUPS_PER_LEAD`, `MAX_FOLLOWUP_DRAFTS_PER_USER_PER_RUN` | O | No | Tuning |
| `LANGSMITH_*` | O | Key: yes | Tracing |
| `NEXT_PUBLIC_API_URL` (`.env.local`) | R | No | App |
| `NEXT_PUBLIC_SUPABASE_URL` (`.env.local`) | R | No | App |
| `NEXT_PUBLIC_SUPABASE_ANON_KEY` (`.env.local`) | R | No (public by design) | App |
| `NEXT_PUBLIC_DISABLE_SIGNUP` (`.env.local`) | O | No | App |
| `SUPABASE_INTERNAL_URL` (app server env) | O (containers) | No | App |
| `NEXT_PUBLIC_SITE_URL` (`.env.local`) | O | No | App |
| `NEXT_PUBLIC_SITE_URL`, `NEXT_PUBLIC_BOOK_DEMO_URL` (`clonet-landing/.env`) | O | No | Landing |
