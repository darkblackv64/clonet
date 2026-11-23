# Clonett webserver (API)

FastAPI server connecting the frontend with the deep research agent.

## Quick Start

### 1. Install dependencies

```bash
cd webserver
uv sync
```

### 2. Configure `.env`

```bash
cp .env.example .env     # then fill in; every variable is documented in the file
```

Minimum to boot: `DATABASE_URL`, `SUPABASE_URL`, `OPENROUTER_API_KEY`. Every integration is optional. Apply `migrations/*.sql` in order first (see [docs/16-self-hosting.md](../docs/16-self-hosting.md)).

#### Setting up HubSpot Integration

1. **Create a HubSpot App:**
   - Go to [HubSpot Developer Portal](https://developers.hubspot.com/)
   - Create a new app or use an existing one
   - Navigate to "Auth" section

2. **Configure OAuth Settings:**
   - **Redirect URI**: `http://localhost:8000/api/v1/auth/hubspot/callback`
   - **Scopes**: Select the following scopes:
     - `crm.objects.contacts.read`
     - `crm.objects.contacts.write`
     - `crm.objects.deals.read`
     - `crm.objects.deals.write`
     - `crm.objects.companies.read`
     - `crm.objects.companies.write`

3. **Get Credentials:**
   - Copy the **Client ID** and **Client Secret** from your app settings
   - Add them to your `.env` file as `HUBSPOT_CLIENT_ID` and `HUBSPOT_CLIENT_SECRET`

4. **For Production:**
   - Update `HUBSPOT_REDIRECT_URI` to your production callback URL
   - Ensure the redirect URI matches exactly what's configured in HubSpot

### 3. Run the server

```bash
uv run python main.py
```

Or with uvicorn directly:

```bash
uv run uvicorn main:app --reload --port 8000
```

The API will be available at `http://localhost:8000`.

## Tests

```bash
uv sync --extra dev
uv run pytest -q          # unit tests; database-backed tests are skipped
```

About a third of the tests need a real Postgres (they check who can see whose data).
Run them against a throwaway container, never a real database:

```bash
docker run -d --name clonet-test-pg -e POSTGRES_PASSWORD=test -e POSTGRES_DB=clonet_test \
    -p 54329:5432 postgres:16-alpine
scripts/setup_test_db.sh postgresql://postgres:test@localhost:54329/clonet_test   # needs psql
TEST_DATABASE_URL=postgresql+asyncpg://postgres:test@localhost:54329/clonet_test uv run pytest -q
```

CI (`../.github/workflows/webserver.yml`) does the same and fails if any database test is skipped.

## Outreach safety settings (optional environment variables)

| Variable | Default | Effect |
|---|---|---|
| `OUTREACH_DAILY_SEND_CAP` | 30 | Max lead-outreach emails per user per rolling 24h. `0` disables. |
| `FOLLOWUP_AFTER_DAYS` | 3 | Days of silence before a follow-up draft is proposed. |
| `MAX_FOLLOWUPS_PER_LEAD` | 2 | Follow-ups sent to one lead before the system stops. |
| `MAX_FOLLOWUP_DRAFTS_PER_USER_PER_RUN` | 10 | Follow-up drafts created per user per hourly run. |

Follow-ups are only drafted; a human still approves every send.

## Security settings (set these in production)

| Variable | Default | Effect |
|---|---|---|
| `CREDENTIALS_ENCRYPTION_KEY` | unset | Fernet key(s) that encrypt stored OAuth tokens. Comma-separate `new,old` to rotate. Existing rows: `uv run python scripts/encrypt_existing_credentials.py`. |
| `REQUIRE_CREDENTIALS_ENCRYPTION` | off | `true` refuses to store tokens in plain text when no key is set. |
| `CORS_ALLOW_ORIGINS` | `FRONTEND_URL` + `localhost:3000` | Comma-separated browser origins allowed to call the API. |
| `RATE_LIMIT_DISABLED` | off | `true` disables per-user rate limits (local load tests only). |

Background jobs take a Postgres advisory lock, so use a direct or session-pooler `DATABASE_URL` (port 5432). Details: [SECURITY.md](../SECURITY.md).


## API Endpoints

| Endpoint | Method | Description |
|----------|--------|-------------|
| `/api/v1/health` | GET | Health check |
| `/api/v1/chat/sessions` | POST | Create session |
| `/api/v1/chat/sessions` | GET | List sessions |
| `/api/v1/chat/sessions/{id}` | GET | Get session with messages |
| `/api/v1/chat/sessions/{id}` | DELETE | Delete session |
| `/api/v1/chat/message` | POST | Send message (non-streaming) |
| `/api/v1/chat/stream` | POST | Send message (SSE streaming) |
| `/api/v1/org` | GET / PATCH | My team (members, roles); admins can rename it |
| `/api/v1/org/invites` | POST / GET | Admins create / list invite links |
| `/api/v1/org/invites/{id}` | DELETE | Admins revoke an invite |
| `/api/v1/org/invites/accept` | POST | Join a team with an invite token |
| `/api/v1/org/members/{user_id}` | PATCH / DELETE | Change function or permission; admins remove someone (`?reassign_to=` takes over their projects) |
| `/api/v1/deals/{id}/members` | GET / POST | Who works a project; the owner adds a teammate |
| `/api/v1/deals/{id}/members/{user_id}` | DELETE | Owner removes a collaborator, or a collaborator leaves |
| `/api/v1/deals/{id}/handoff` | POST | Owner hands the project to someone on the team |
| `/api/v1/deals/{id}/handoffs` | GET | Handoff history |
| `/api/v1/org/admin/summary` | GET | Admin: totals, quiet projects, per-owner breakdown |
| `/api/v1/org/admin/projects` | GET | Admin: every project in the team (filters: owner, quiet) |
| `/api/v1/org/admin/projects/{id}` | GET | Admin: read-only detail of one project |
| `/api/v1/org/admin/projects/{id}/reassign` | POST | Admin: move any project to another person on the team |
| `/api/v1/org/admin/audit` | GET | Admin: log of actions the assistant proposed (no contents) |
| `/api/v1/org/admin/events` | GET | Admin: team change log (joins, removals, role changes, reassignments, renames, invites) |
| `/api/v1/deals/page` | GET | One page of your projects, searched/filtered/sorted by the server (`q`, `view`, `sort`, `limit`, `offset`) |
| `/api/v1/deals/{id}/context` | GET | The project's shared timeline (summaries people chose to share) |
| `/api/v1/deals/{id}/context/{item_id}` | DELETE | Withdraw an item (its author, or the project owner) |
| `/api/v1/deals/{id}/context/share-email` | POST | Read MY mailbox for this customer, draft summaries, return an approval card (nothing shared until approved) |

Team model, rules and test results: `docs/12-multiplayer-team-model-plan.md` in the parent repo.

## API Docs

- Swagger UI: http://localhost:8000/docs
- ReDoc: http://localhost:8000/redoc