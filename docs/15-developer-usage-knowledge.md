# 15 — Developer usage knowledge

Practical notes for working on Clonett. Everything here was checked against the code; where something was not checked it says so. Update this file when you learn something non-obvious.

**Legend:** SSE = server-sent events (the one-way stream the chat uses). OAuth = the "Log in with X" permission flow. `invalid_grant` = Google's error for a dead refresh token. CRM = customer relationship management tool (HubSpot, Salesforce). PII = personal data about a person.

---

## 1. Repo layout

`clonet` is a single monorepo (it was three git submodules until 2026-11-22; their history was not carried over).

| Folder | What it is | Stack |
|---|---|---|
| `webserver/` | API, agent, integrations, lead pipeline | Python, FastAPI, LangChain, Postgres |
| `sales-frontend/apps/web/` | The app UI | Next.js, TypeScript, pnpm |
| `clonet-landing/` | Marketing page | Next.js |
| `docs/` | Numbered product and technical docs (this file is 15) | Markdown |
| `.github/` | CI workflows (one per app, plus a secret scan), issue/PR templates | YAML |

Changes land through ordinary pull requests against `main`; see `CONTRIBUTING.md`. CI runs only the workflow for the folders a PR touches.

## 2. Running locally

```bash
# backend (http://localhost:8000, docs at /docs)
cd webserver && uv sync && uv run uvicorn main:app --reload --port 8000

# frontend (http://localhost:3000)
cd sales-frontend/apps/web && pnpm install && pnpm dev
```

- Backend config lives in `webserver/.env` (OpenRouter key, Google/HubSpot/etc. OAuth client ids and secrets). `config.py` reads it.
- Frontend config lives in `sales-frontend/apps/web/.env.local`.
- Backend `--reload` picks up Python edits; the frontend hot-reloads.
- The LLM goes through OpenRouter. Default model `anthropic/claude-haiku-4.5` (`OPENROUTER_MODEL`). Output is capped at 4096 tokens (`LLM_MAX_TOKENS`) because uncapped requests get HTTP 402 on low-credit keys.
- CORS allows only `FRONTEND_URL`, `localhost:3000` and anything in `CORS_ALLOW_ORIGINS`, with methods GET, POST, PUT, PATCH, DELETE, OPTIONS and headers `Authorization`, `Content-Type`, `Accept`. If a new frontend call sends a custom header, add it to `config.py` or the browser blocks it. A missing method shows up as a browser-only failure (the call works in curl). PATCH was missing once and broke saving edited drafts.

## 3. Tests

```bash
cd webserver
uv sync --extra dev
uv run pytest -q                      # ~560 pass; ~148 database tests skip
uv run pytest -q tests/test_x.py      # one file
```

- About a third of tests need Postgres and skip without it. Run them against a **throwaway** container (see `webserver/README.md`), never a real database. `tests/test_environment_guard.py` exists to stop tests touching a real one.
- CI fails if any database test is skipped.
- Frontend: `pnpm test` (Vitest), `pnpm lint`.
- Patch where the name is **looked up**, not where it is defined: `patch("integrations.slack.service.slack_auth_manager")`, not `patch("integrations.slack.auth.slack_auth_manager")`.
- When a bug is fixed, add the regression test in the same change. Most test files open with a docstring explaining the bug they pin; follow that.

## 4. Backend map (`webserver/`)

| Path | Role |
|---|---|
| `main.py`, `config.py`, `deps.py` | App wiring, settings, dependency injection (current user, DB session) |
| `routers/` | HTTP endpoints. `chat.py` is the big one (chat, SSE stream, popup/confirmation signals). `routers/integrations/<provider>.py` hold OAuth connect/status/disconnect |
| `agents/` | The assistant: `orchestrator.py`, `prompts.py` (system prompt), `*_tool.py` (tools the model can call), `deep_research.py` |
| `integrations/<provider>/` | One folder per external tool: `auth.py` (tokens), `service.py` (API client), `tools.py` (LangChain tools the agent calls) |
| `integrations/credentials_store.py` | Saves tokens: one row per (user, provider) in `integration_credentials` |
| `services/` | Business logic: lead pipeline, drafting, follow-ups, reply sync, send guard, team views |
| `database/`, `migrations/`, `models.py` | Postgres schema, migrations, API models |
| `tests/` | pytest |

Providers: `gmail`, `calendar`, `drive` (all three share `integrations/google/`), `hubspot`, `salesforce`, `slack`, `notion`, `stripe`.

## 5. Integrations: how auth and tools fit together

**Three layers per provider.**
1. `auth.py` — an `*AuthManager` keeps credentials in an in-memory cache and persists them through `credentials_store`.
2. `service.py` — the HTTP client. Raises `<Provider>APIError`.
3. `tools.py` — `@tool` functions the agent calls. They catch the API error and return a **string** (`"HubSpot API error: ..."`). Tools return text, they do not raise.

**user_id is not what the model passes.** The model often sends the placeholder `"default"`. `credentials_store.resolve_user_id` swaps in the real authenticated user. Never keep a tools-local credential cache keyed on the model's `user_id`: that bug ("not connected" for connected users) already happened once.

**Sync tools, async code.** Tool bodies are sync; services are async. `services/run_async.py` runs the coroutine on a fresh event loop in a worker thread. That is why `credentials_store` opens one-shot `asyncpg` connections instead of using the shared pool (pool connections belong to the main loop and fail with "attached to a different loop").

**Stripe is different:** key-based, not OAuth. It has its own key modal and is excluded from the connect popup.

## 6. Dead-token handling ("not connected" contract)

This is the rule the chat relies on. **A tool result containing the phrase `not connected` plus the provider name is what makes the chat open the connect popup, and then resume the request.**

Flow:
1. A tool runs with a revoked or expired token.
2. The auth/service layer detects it, **deletes the stored credentials** (cache and database row), and the tool returns `"<Provider> not connected: ..."`.
3. `routers/chat.py` sees the phrase in the tool result and **sends the connect popup itself**; it does not wait for the model to call `request_integration_connect` (the model may crash, hit a rate limit, or keep retrying the dead tool). It does this for the turn's first real tool, and for any later "not connected" provider the user's message names ("check slack and gmail"). If the model also asks, the popup is not repeated. A model crash mid-stream now ends with a readable `error` event (rate limit, out of credit) instead of the browser's "network error".
4. The API streams an `integration_connect_requested` SSE event. The frontend (`IntegrationConnectPopup`) opens, the user connects, and polls `status` until `connected`.
5. `useChatStream.resumeAfterIntegrationConnect` sends a synthetic message ("Gmail is connected now — please continue with what I just asked") so the agent retries without the user retyping.

What counts as a dead token, per provider:

| Provider | Detected when | Where |
|---|---|---|
| Gmail, Calendar, Drive | Refresh raises `RefreshError` (`invalid_grant`) | `integrations/google/auth.py::get_credentials` returns `None` |
| HubSpot, Salesforce | Refresh answers 400/401, then request still 401 | `auth.py::refresh_credentials` revokes; `service.py::_make_request` raises "… not connected" |
| Slack | HTTP 401, or `ok:false` with `invalid_auth`, `token_revoked`, `token_expired`, `account_inactive`, `not_authed` | `slack/service.py::_drop_dead_credentials` |
| Notion | HTTP 401 | `notion/service.py::_make_request` |

Rules when you add or change an integration:
- Keep the exact phrase `<Provider> not connected` in the message. Renaming it silently disables the popup. `tests/test_dead_token_reads_as_not_connected.py` guards this.
- Do **not** revoke on transient failures (timeouts, 5xx, network). Only on responses that mean the grant is gone. Revoking a good token logs the user out for no reason.
- The popup only fires when (a) the user's message names the provider, **or** (b) the failing call is the **first** tool call of the turn. This is deliberate (`_is_legitimate_connect_request`): the model once popped dialogs speculatively. Side effect: a vague request ("follow up with Priya") whose first tool call succeeds and whose second hits a dead token will not open the popup; the user is told to go to Settings → Connections.
- Frontend slugs must match the backend: `hubspot, salesforce, calendar, gmail, drive, slack, notion`.

### Why Google tokens die (check in this order)
1. OAuth app in **Testing** mode on Google Cloud: refresh tokens expire after 7 days. Move to Production (sensitive Gmail scopes may need Google verification).
2. User revoked access or changed password.
3. Unused for 6 months, or over the 100-refresh-tokens-per-client limit.
4. The client id/secret changed. Tokens are refreshed with the id/secret saved **with the token** (`extra` column), not the current `.env`.

## 7. Lead pipeline and outreach safety

Flow (all in `webserver/services/`): import CSV (`lead_import`) → verify email (`lead_verification`, includes a mail-server check) → enrich (`lead_enrichment`) → prioritize (`lead_prioritization`) → draft (`lead_drafting`, checked by `draft_lint`) → **a human approves** → send (`send_guard`) → sync replies (`lead_reply_sync`, `lead_reply_intent`) → follow-ups (`lead_followups`).

Invariants worth keeping:
- **Nothing is sent without human approval.** Follow-ups are only drafted.
- `send_guard` enforces `OUTREACH_DAILY_SEND_CAP` (default 30 per user per rolling 24 h; `0` disables).
- `FOLLOWUP_AFTER_DAYS` (3), `MAX_FOLLOWUPS_PER_LEAD` (2), `MAX_FOLLOWUP_DRAFTS_PER_USER_PER_RUN` (10) limit follow-up volume.
- Approving unfinished text (placeholders left in) is refused; edited drafts are re-checked and the review notes show on the approval card.
- Pilot v1 contact is email only.
- **Reply rule (`services/lead_reply_sync.py`).** Any real reply except a no turns the lead into a project (a converted lead, linked to a deal). `interested` / `meeting_time_proposed`: draft the reply, then convert. `unclear`: convert, no draft. `opt_out` (explicit remove/unsubscribe/stop request or spam threat): do-not-contact at once, no conversion. `declined` (plain "no"): the lead is paused as `awaiting_decision` (migration 014): no sends, no follow-ups, no drafts, no reply syncing. The rep resolves it from the Inbox ("Needs your decision" panel) via `POST /leads/{id}/decision` with `stop` (do-not-contact) or `continue` (converted). The choice is stored in `leads.review_decision`; if reps almost never choose `continue`, `declined` can go back to automatic blocking. Check model changes with `uv run python scripts/eval_reply_intent.py all` (labeled synthetic replies; dev and held-out sets; prints "dangerous" = lead wrongly blocked for good, and "needless pauses"); use a paid `OPENROUTER_MODEL`, the free one rate-limits. `out_of_office`: not an answer; the lead returns to its previous status so follow-ups resume. `classifier_error` (model call failed): leave for a human, never convert. Converted leads keep having their Gmail thread read for 30 days after our last message, and sending to a converted lead keeps it `converted`.
- If Gmail is disconnected, drafts and sends stop silently from the user's view. That means lost follow-ups, so the reconnect popup in section 6 matters for the pilot, not only for convenience.

### Platform guards (security)

- **Token encryption:** `credentials_store` encrypts on `save` and decrypts on `load` through `integrations/token_crypto.py`. Never read or write `integration_credentials` columns any other way, or you get ciphertext (or write plain text).
- **Rate limits:** add `dependencies=[Depends(rate_limit('bucket', n, seconds))]` to any new endpoint that calls an LLM or paid API. `tests/test_rate_limit.py` lists the routes that must be limited.
- **Background jobs:** wrap each timer job in `async with job_lock('name') as acquired:` and return if not acquired (see `main.py`).

## 8. Writes to external tools go through confirmation

CRM and similar writes do not execute straight from the model. They go through `services/crm_proposals.py` → an audit row → an approval card in the UI → `services/crm_executors.py` on approval. Do not add a tool that writes to an external system directly; route it through proposals so there is an audit trail and a human gate. (The model's own instruction not to misfire is not reliable; the gates are in code for that reason.)

## 9. Chat protocol (SSE) quick reference

`POST /api/v1/chat/stream` streams events parsed by `sales-frontend/apps/web/src/lib/chat/stream-parser.ts`. Relevant ones: tokens (text), tool-call/sub-agent activity, confirmation envelopes (approval cards), and `integration_connect_requested {provider}`. To add an event: emit it in `routers/chat.py` (`_create_sse_event`), add it to the union type and `switch` in `stream-parser.ts` (plus its test), and handle it in `useChatStream.ts`.

The non-streaming `POST /chat/message` returns the same signals in fields (`confirmation_required`, `integration_connect_requested`). Keep both paths in sync.

## 10. Frontend map (`sales-frontend/apps/web/src/`)

| Path | Role |
|---|---|
| `app/(app)/…` | Authenticated pages (chat, settings/account/connections, team, join) |
| `app/(auth)/…` | Login, `integration-success` landing after OAuth |
| `components/chat/` | `ChatView`, `useChatStream` (all streaming state), `IntegrationConnectPopup` |
| `components/leads/`, `inbox/`, `projects/` | Lead and project views |
| `components/integrations/` | Connection cards, Stripe key modal |
| `lib/api-client.ts` | Single typed client for the backend |
| `lib/chat/stream-parser.ts` | SSE parsing (has tests) |
| `lib/types.ts` | Shared types, including `OAuthIntegrationProvider` |

Style: Tailwind with CSS variables (`var(--text-primary)` etc.), `lucide-react` icons. Match neighbouring components rather than introducing new patterns.

## 11. Conventions to match

- Python: single quotes, type hints, short docstrings that explain **why**. Comments in this codebase explain past bugs; keep that habit and say what broke.
- Keep fixes narrow: change the layer that owns the behaviour (for example token refresh in `auth.py`), not each caller.
- Return strings from agent tools; never let an exception escape a tool.
- Minimise personal data (PII) in logs, tests and docs. Use `example.com` addresses.
- Commit messages: imperative, say what and why.

## 12. Known gaps (as of 2026-10-26)

- The popup gate (section 6) can suppress the popup for vague requests. Not yet solved.
- Slack and Notion tokens were assumed not to expire; the 401 handling is based on API behaviour, not tested against a real revoked workspace.
- The dead-token flow was verified with unit tests only, not end to end in a browser. To test it: revoke the app at myaccount.google.com/permissions, ask for a Gmail draft in chat, expect the popup, connect, expect the draft to be created.
- `clonet-landing` has no documentation here beyond its README.
- Open work is tracked in `ROADMAP.md` at the repo root; to run your own instance see doc 16.

## 13. Debugging checklist

| Symptom | Look at |
|---|---|
| Tool says "not connected" for a connected user | `resolve_user_id`; was a tools-local cache added? Is `integration_credentials` row present? |
| Browser request fails, curl works | CORS origins, methods and headers in `config.py` (is the UI origin in `FRONTEND_URL`/`CORS_ALLOW_ORIGINS`?) |
| LLM call returns 402 | Output cap (`LLM_MAX_TOKENS`) vs. OpenRouter credit |
| Popup never opens after a tool error | Does the error text contain `<Provider> not connected`? Was it the first tool call and does the user message name the provider? |
| Popup says "connected" immediately but tool still fails | Status endpoint reports connected from a cache while the token is dead; check the dead-token handling clears the cache |
| HTTP 429 from the API | Per-user rate limit (`services/rate_limit.py`); `Retry-After` says when. `RATE_LIMIT_DISABLED=true` for local load tests |
| `CredentialEncryptionError` / every integration "not connected" after a deploy | `CREDENTIALS_ENCRYPTION_KEY` missing or changed. Restore the old key (use `new,old` while rotating) |
| Database tests skipped locally | Set `TEST_DATABASE_URL` to a throwaway Postgres |
